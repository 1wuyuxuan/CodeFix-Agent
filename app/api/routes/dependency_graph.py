
import os
from collections import defaultdict
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.crud import repository as repository_crud
from app.db.session import get_db
from app.services.dependency_analyzer import (
    EXCLUDED_DIRS,
    analyze_repository_dependencies,
)


router = APIRouter(
    prefix="/api/v1/repositories",
    tags=["Dependency Graph"],
)


def _get_layer(file_path: str) -> str:
    """根据文件路径判断所属模块。"""

    parts = Path(file_path).parts

    if len(parts) >= 2 and parts[0] == "app":
        layers = {
            "api": "api",
            "services": "service",
            "crud": "crud",
            "models": "model",
            "schemas": "schema",
            "db": "database",
        }
        return layers.get(parts[1], "app")

    if parts and parts[0] == "tests":
        return "test"

    if parts and parts[0] == "alembic":
        return "migration"

    return "other"


def _list_python_files(root: Path) -> list[str]:
    """获取仓库中参与分析的 Python 文件。"""

    files = []

    for current_root, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in EXCLUDED_DIRS
        )

        for filename in sorted(filenames):
            if not filename.endswith(".py"):
                continue

            file_path = Path(current_root) / filename

            relative_path = file_path.relative_to(root).as_posix()
            files.append(relative_path)

    return sorted(files)


def _find_cycles(edges: list[dict]) -> list[list[str]]:
    """根据文件依赖边检测循环依赖。"""

    graph = defaultdict(set)

    for edge in edges:
        graph[edge["source"]].add(edge["target"])

    state = {}
    stack = []
    cycles = []
    seen = set()

    nodes = set(graph)

    for targets in graph.values():
        nodes.update(targets)

    def dfs(node: str):
        state[node] = 1
        stack.append(node)

        for target in sorted(graph[node]):
            if state.get(target, 0) == 0:
                dfs(target)

            elif state.get(target) == 1:
                start = stack.index(target)
                cycle = stack[start:] + [target]
                signature = tuple(cycle)

                if signature not in seen:
                    seen.add(signature)
                    cycles.append(cycle)

        stack.pop()
        state[node] = 2

    for node in sorted(nodes):
        if state.get(node, 0) == 0:
            dfs(node)

    return cycles


@router.get("/{repository_id}/dependency-graph")
def read_repository_dependency_graph(
    repository_id: int,
    db: Session = Depends(get_db),
):
    """获取指定代码仓库的文件依赖关系图。"""

    # 1. 查询仓库
    repository = repository_crud.get_repository(
        db,
        repository_id,
    )

    if repository is None:
        raise HTTPException(
            status_code=404,
            detail="Repository not found",
        )

    # 2. 检查仓库路径
    if not repository.local_path:
        raise HTTPException(
            status_code=400,
            detail="Repository local path is not configured",
        )

    root = Path(repository.local_path).expanduser().resolve()

    if not root.is_dir():
        raise HTTPException(
            status_code=400,
            detail="Repository local path does not exist",
        )

    # 3. 执行依赖分析
    try:
        result = analyze_repository_dependencies(root)

    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    analysis_summary = result["summary"]
    definitions = result["definitions"]
    call_sites = result["call_sites"]

    # 4. 初始化文件节点
    python_files = _list_python_files(root)

    node_data = {}

    for file_path in python_files:
        node_data[file_path] = {
            "id": file_path,
            "label": Path(file_path).name,
            "layer": _get_layer(file_path),
            "definition_count": 0,
            "function_count": 0,
            "class_count": 0,
            "incoming_dependency_count": 0,
            "outgoing_dependency_count": 0,
        }

    # 5. 统计每个文件中的函数和类
    for definition in definitions:
        file_path = Path(definition["file"]).as_posix()

        if file_path not in node_data:
            continue

        node = node_data[file_path]

        node["definition_count"] += 1

        if definition["kind"] == "function":
            node["function_count"] += 1

        elif definition["kind"] == "class":
            node["class_count"] += 1

    # 6. 汇总跨文件调用关系
    edge_data = {}

    for call in call_sites:
        source = call.get("caller_file")

        if not source:
            continue

        source = Path(source).as_posix()

        if source not in node_data:
            continue

        for target in call.get("candidate_targets") or []:
            target_file = target.get("file")

            if not target_file:
                continue

            target_file = Path(target_file).as_posix()

            # 排除同文件调用和无效目标
            if target_file == source:
                continue

            if target_file not in node_data:
                continue

            edge_key = (source, target_file)

            if edge_key not in edge_data:
                edge_data[edge_key] = {
                    "source": source,
                    "target": target_file,
                    "call_count": 0,
                    "calls": [],
                }

            edge = edge_data[edge_key]
            edge["call_count"] += 1

            edge["calls"].append({
                "caller": (
                    call.get("caller_qualified_name")
                    or call.get("caller_name")
                ),
                "call_name": call.get("call_name"),
                "caller_lineno": call.get("lineno"),
                "target": target.get("qualified_name"),
                "target_kind": target.get("kind"),
                "target_lineno": target.get("lineno"),
                "resolution_method": call.get("resolution_method"),
            })

    # 7. 整理依赖边
    edges = sorted(
        edge_data.values(),
        key=lambda item: (item["source"], item["target"]),
    )

    # 8. 统计节点的入度和出度
    for edge in edges:
        node_data[edge["source"]][
            "outgoing_dependency_count"
        ] += 1

        node_data[edge["target"]][
            "incoming_dependency_count"
        ] += 1

    nodes = [
        node_data[file_path]
        for file_path in sorted(node_data)
    ]

    # 9. 检测循环依赖
    cycles = _find_cycles(edges)

    # 10. 生成统计摘要
    cross_file_call_count = sum(
        edge["call_count"]
        for edge in edges
    )

    summary = {
        "python_file_count": analysis_summary.get(
            "python_file_count", 0
        ),
        "node_count": len(nodes),
        "definition_count": analysis_summary.get(
            "definition_count", 0
        ),
        "function_count": analysis_summary.get(
            "function_count", 0
        ),
        "class_count": analysis_summary.get(
            "class_count", 0
        ),
        "call_site_count": analysis_summary.get(
            "call_site_count", 0
        ),
        "resolved_call_count": analysis_summary.get(
            "resolved_call_count", 0
        ),
        "dependency_edge_count": len(edges),
        "cross_file_call_count": cross_file_call_count,
        "cycle_count": len(cycles),
        "parse_error_file_count": analysis_summary.get(
            "parse_error_file_count", 0
        ),
    }

    # 11. 返回依赖图
    return {
        "repository_id": repository_id,
        "repository_name": repository.name,
        "summary": summary,
        "nodes": nodes,
        "edges": edges,
        "cycles": cycles,
    }


def _build_function_call_graph(
    definitions: list[dict],
    call_sites: list[dict],
):
    """根据 AST 分析结果构建函数级调用关系图。"""

    # 1. 初始化函数节点
    node_data = {}
    definitions_by_scope = defaultdict(list)

    for definition in definitions:
        if definition.get("kind") != "function":
            continue

        file_path = Path(definition["file"]).as_posix()
        qualified_name = definition["qualified_name"]
        lineno = definition.get("lineno")

        node_id = f"{file_path}::{qualified_name}@{lineno}"

        node_data[node_id] = {
            "id": node_id,
            "label": definition["name"],
            "qualified_name": qualified_name,
            "file": file_path,
            "lineno": lineno,
            "end_lineno": definition.get("end_lineno"),
            "parent_class": definition.get("parent_class"),
            "is_async": definition.get("is_async", False),
            "incoming_call_count": 0,
            "outgoing_call_count": 0,
        }

        definitions_by_scope[
            (file_path, qualified_name)
        ].append(node_id)

    # 2. 初始化调用关系
    edge_data = {}

    resolved_call_site_count = 0
    ambiguous_call_site_count = 0
    unmapped_caller_call_site_count = 0
    module_level_call_site_count = 0

    for call in call_sites:

        caller_file = call.get("caller_file")
        caller_name = call.get("caller_qualified_name")

        if not caller_file or not caller_name:
            unmapped_caller_call_site_count += 1
            continue

        caller_file = Path(caller_file).as_posix()

        # 模块级调用不属于函数级调用图
        if caller_name == "<module>":
            module_level_call_site_count += 1
            continue

        # 3. 定位调用者函数
        source_candidates = definitions_by_scope.get(
            (caller_file, caller_name),
            [],
        )

        # 无法唯一确定调用者时不建立错误关系
        if len(source_candidates) != 1:
            unmapped_caller_call_site_count += 1
            continue

        source_id = source_candidates[0]

        # 4. 定位被调用函数
        candidate_targets = call.get("candidate_targets") or []

        target_ids = []

        for target in candidate_targets:

            # 当前版本只处理函数调用，不处理类构造调用
            if target.get("kind") != "function":
                continue

            target_file = target.get("file")
            target_name = target.get("qualified_name")

            if not target_file or not target_name:
                continue

            target_file = Path(target_file).as_posix()

            target_candidates = definitions_by_scope.get(
                (target_file, target_name),
                [],
            )

            target_lineno = target.get("lineno")

            # 优先根据定义行号确定目标
            exact_candidates = [
                item
                for item in target_candidates
                if node_data[item]["lineno"] == target_lineno
            ]

            if len(exact_candidates) == 1:
                target_id = exact_candidates[0]

            elif len(target_candidates) == 1:
                target_id = target_candidates[0]

            else:
                continue

            if target_id not in target_ids:
                target_ids.append(target_id)

        if not target_ids:
            continue

        resolved_call_site_count += 1

        is_ambiguous = len(candidate_targets) > 1

        if is_ambiguous:
            ambiguous_call_site_count += 1

        # 5. 建立调用边
        for target_id in target_ids:

            edge_key = (source_id, target_id)

            if edge_key not in edge_data:
                edge_data[edge_key] = {
                    "source": source_id,
                    "target": target_id,
                    "call_count": 0,
                    "calls": [],
                }

            edge = edge_data[edge_key]

            edge["call_count"] += 1

            edge["calls"].append({
                "caller": caller_name,
                "call_name": call.get("call_name"),
                "call_lineno": call.get("lineno"),
                "target": node_data[target_id]["qualified_name"],
                "target_lineno": node_data[target_id]["lineno"],
                "resolution_method": call.get("resolution_method"),
                "is_ambiguous": is_ambiguous,
                "candidate_target_count": len(candidate_targets),
            })

    # 6. 整理调用边
    edges = sorted(
        edge_data.values(),
        key=lambda item: (
            item["source"],
            item["target"],
        ),
    )

    # 7. 统计函数调用入度和出度
    for edge in edges:

        call_count = edge["call_count"]

        node_data[edge["source"]][
            "outgoing_call_count"
        ] += call_count

        node_data[edge["target"]][
            "incoming_call_count"
        ] += call_count

    # 8. 整理函数节点
    nodes = [
        node_data[node_id]
        for node_id in sorted(node_data)
    ]

    # 9. 检测函数级循环调用
    cycles = _find_cycles(edges)

    # 10. 生成统计摘要
    same_file_call_count = sum(
        edge["call_count"]
        for edge in edges
        if (
            node_data[edge["source"]]["file"]
            == node_data[edge["target"]]["file"]
        )
    )

    cross_file_call_count = sum(
        edge["call_count"]
        for edge in edges
        if (
            node_data[edge["source"]]["file"]
            != node_data[edge["target"]]["file"]
        )
    )

    summary = {
        "function_count": len(nodes),
        "call_site_count": len(call_sites),
        "resolved_function_call_site_count": resolved_call_site_count,
        "ambiguous_function_call_site_count": ambiguous_call_site_count,
        "unmapped_caller_call_site_count": unmapped_caller_call_site_count,
        "module_level_call_site_count": module_level_call_site_count,
        "function_call_edge_count": len(edges),
        "function_call_reference_count": sum(
            edge["call_count"]
            for edge in edges
        ),
        "same_file_call_count": same_file_call_count,
        "cross_file_call_count": cross_file_call_count,
        "cycle_count": len(cycles),
    }

    return {
        "summary": summary,
        "nodes": nodes,
        "edges": edges,
        "cycles": cycles,
    }


@router.get("/{repository_id}/function-call-graph")
def read_repository_function_call_graph(
    repository_id: int,
    db: Session = Depends(get_db),
):
    """获取指定代码仓库的函数级调用关系图。"""

    # 1. 查询仓库
    repository = repository_crud.get_repository(
        db,
        repository_id,
    )

    if repository is None:
        raise HTTPException(
            status_code=404,
            detail="Repository not found",
        )

    # 2. 检查仓库路径
    if not repository.local_path:
        raise HTTPException(
            status_code=400,
            detail="Repository local path is not configured",
        )

    root = Path(repository.local_path).expanduser().resolve()

    if not root.is_dir():
        raise HTTPException(
            status_code=400,
            detail="Repository local path does not exist",
        )

    # 3. 执行 AST 依赖分析
    try:
        result = analyze_repository_dependencies(root)

    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    # 4. 构建函数级调用图
    graph = _build_function_call_graph(
        result["definitions"],
        result["call_sites"],
    )

    # 5. 返回结果
    return {
        "repository_id": repository_id,
        "repository_name": repository.name,
        "summary": graph["summary"],
        "nodes": graph["nodes"],
        "edges": graph["edges"],
        "cycles": graph["cycles"],
    }