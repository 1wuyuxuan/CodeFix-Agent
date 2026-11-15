
from pathlib import Path

from app.services.change_analyzer import (
    analyze_repository_changes,
)
from app.services.dependency_analyzer import (
    analyze_repository_dependencies,
)
from app.services.git_analyzer import get_file_diff


DEFAULT_MAX_DIFF_CHARS = 12000
DEFAULT_MAX_SOURCE_LINES = 100
DEFAULT_MAX_RELATED_SYMBOLS = 10



def read_source_range(
    root: Path,
    relative_path: str,
    start_line: int,
    end_line: int,
    max_lines: int = DEFAULT_MAX_SOURCE_LINES,
) -> dict | None:
    """读取指定文件的代码片段。"""

    # 1. 检查代码片段长度限制
    if max_lines <= 0:
        raise ValueError(
            "max_lines must be greater than 0"
        )

    # 2. 规范化仓库根目录
    resolved_root = Path(root).expanduser().resolve()

    # 3. 检查文件路径是否合法
    relative_file_path = Path(relative_path)

    # 只允许传入相对于仓库根目录的路径
    # 同时拒绝绝对路径和带盘符的路径
    if relative_file_path.is_absolute() or relative_file_path.drive:
        return None

    # 4. 规范化目标文件路径
    file_path = (
        resolved_root / relative_file_path
    ).resolve()

    # 5. 防止路径越界
    try:
        file_path.relative_to(resolved_root)
    except ValueError:
        return None

    # 6. 检查文件是否存在
    if not file_path.is_file():
        return None

    # 7. 读取文件内容
    try:
        lines = file_path.read_text(
            encoding="utf-8-sig",
            errors="replace",
        ).splitlines()
    except OSError:
        return None

    if not lines:
        return None

    # 8. 修正代码行范围
    start_line = max(1, start_line)

    # 起始行超过文件长度时，返回 None
    if start_line > len(lines):
        return None

    end_line = min(
        len(lines),
        max(start_line, end_line),
    )

    # 9. 限制代码片段长度
    if end_line - start_line + 1 > max_lines:
        end_line = start_line + max_lines - 1

    # 10. 返回代码片段
    return {
        "start_line": start_line,
        "end_line": end_line,
        "content": "\n".join(
            lines[start_line - 1:end_line]
        ),
    }




def match_definition(
    symbol: dict,
    relative_path: str,
    definitions: list[dict],
) -> dict | None:
    """将变更分析中的符号匹配到依赖分析中的定义。"""

    symbol_type = symbol.get("type")
    symbol_name = symbol.get("name")

    # 统一使用正斜杠，避免 Windows 和 Linux 路径格式不同
    normalized_relative_path = Path(
        relative_path.replace("\\", "/")
    ).as_posix()

    candidates = []

    for item in definitions:
        item_file = item.get("file")

        if not isinstance(item_file, str):
            continue

        normalized_item_file = Path(
            item_file.replace("\\", "/")
        ).as_posix()

        if normalized_item_file != normalized_relative_path:
            continue

        if item.get("name") != symbol_name:
            continue

        if item.get("kind") != symbol_type:
            continue

        candidates.append(item)

    if not candidates:
        return None

    # 检查变更符号的行号信息
    symbol_start = symbol.get("lineno")

    if not isinstance(symbol_start, int) or symbol_start < 1:
        return None

    symbol_end = symbol.get("end_lineno", symbol_start)

    if (
        not isinstance(symbol_end, int)
        or symbol_end < symbol_start
    ):
        return None

    # 计算两个定义之间的行号重叠范围
    def overlap_size(item: dict):
        item_start = item.get("lineno")
        item_end = item.get("end_lineno", item_start)

        if (
            not isinstance(item_start, int)
            or not isinstance(item_end, int)
            or item_start < 1
            or item_end < item_start
        ):
            return 0

        start = max(symbol_start, item_start)
        end = min(symbol_end, item_end)

        return max(0, end - start + 1)

    # 优先选择重叠范围最大的定义
    candidates.sort(
        key=overlap_size,
        reverse=True,
    )

    if overlap_size(candidates[0]) == 0:
        return None

    return candidates[0]


def get_definition_context(
    root: Path,
    definition: dict,
    max_source_lines: int = DEFAULT_MAX_SOURCE_LINES,
) -> dict:
    """获取函数或类的代码上下文。"""

    source = read_source_range(
        root,
        definition["file"],
        definition["lineno"],
        definition["end_lineno"],
        max_lines=max_source_lines,
    )

    return {
        "kind": definition["kind"],
        "name": definition["name"],
        "qualified_name": definition["qualified_name"],
        "file": definition["file"],
        "lineno": definition["lineno"],
        "end_lineno": definition["end_lineno"],
        "source": source,
    }



def get_related_calls(
    root: Path,
    definition: dict,
    definitions: list[dict],
    call_sites: list[dict],
    max_related: int = DEFAULT_MAX_RELATED_SYMBOLS,
    max_source_lines: int = DEFAULT_MAX_SOURCE_LINES,
) -> dict:
    """获取指定函数的上游调用者和下游项目依赖。"""

    target_file = definition["file"]
    target_name = definition["qualified_name"]

    definition_index = {
        (item["file"], item["qualified_name"]): item
        for item in definitions
    }

    upstream = {}
    downstream = {}

    for call in call_sites:

        # 1. 获取当前函数调用的项目内部函数
        if (
            call["caller_file"] == target_file
            and call["caller_qualified_name"] == target_name
            and call["candidate_targets"]
        ):

            targets = []

            for candidate in call.get("candidate_targets") or []:

                target_definition = definition_index.get(
                    (
                        candidate["file"],
                        candidate["qualified_name"],
                    )
                )

                if target_definition:
                    targets.append(
                        get_definition_context(
                            root,
                            target_definition,
                            max_source_lines,
                        )
                    )

            # 只有成功定位到项目内部定义时才保留
            if targets:

                key = (
                    call["call_name"],
                    call["lineno"],
                )

                downstream[key] = {
                    "call_name": call["call_name"],
                    "lineno": call["lineno"],
                    "resolution_method": call["resolution_method"],
                    "targets": targets,
                }

        # 2. 查找其他函数对当前函数的调用
        # 注意：这里与上面的 if 保持相同缩进
        for candidate in call.get("candidate_targets") or []:

            if (
                candidate["file"] == target_file
                and candidate["qualified_name"] == target_name
            ):

                caller_key = (
                    call["caller_file"],
                    call["caller_qualified_name"],
                )

                # 同一个调用者只构建一次源码上下文
                if caller_key not in upstream:

                    caller_definition = definition_index.get(
                        caller_key
                    )

                    if caller_definition:
                        caller_context = get_definition_context(
                            root,
                            caller_definition,
                            max_source_lines,
                        )
                    else:
                        caller_context = {
                            "kind": "module",
                            "name": call["caller_qualified_name"],
                            "file": call["caller_file"],
                            "source": read_source_range(
                                root,
                                call["caller_file"],
                                max(1, call["lineno"] - 5),
                                call["lineno"] + 5,
                                max_lines=max_source_lines,
                            ),
                        }

                    upstream[caller_key] = {
                        **caller_context,
                        "call_sites": [],
                    }

                # 保存当前调用位置
                upstream_item = upstream[caller_key]

                call_site = {
                    "call_name": call["call_name"],
                    "lineno": call["lineno"],
                    "resolution_method": call["resolution_method"],
                }

                # 防止重复记录
                if call_site not in upstream_item["call_sites"]:
                    upstream_item["call_sites"].append(call_site)

    # 3. 所有调用关系收集完成后统一排序
    for caller in upstream.values():

        caller["call_sites"].sort(
            key=lambda item: (
                item["lineno"],
                item["call_name"],
            )
        )

        # 保留旧字段，兼容原有调用方式
        first_call = caller["call_sites"][0]

        caller["call_name"] = first_call["call_name"]
        caller["call_lineno"] = first_call["lineno"]

    return {
        "upstream_callers": list(
            upstream.values()
        )[:max_related],

        "downstream_dependencies": list(
            downstream.values()
        )[:max_related],
    }




def analyze_changed_symbol(
    root: Path,
    relative_path: str,
    symbol: dict,
    version: str,
    definitions: list[dict],
    call_sites: list[dict],
    max_source_lines: int = DEFAULT_MAX_SOURCE_LINES,
) -> dict:
    """整合单个变更函数或类的代码上下文。"""

    result = {
        "version": version,
        "symbol": symbol,
        "definition": None,
        "source": None,
        "upstream_callers": [],
        "downstream_dependencies": [],
    }

    # 旧版本的行号不能直接与当前工作区定义匹配
    if version == "old":
        return result

    definition = match_definition(
        symbol,
        relative_path,
        definitions,
    )

    if definition is None:
        result["source"] = read_source_range(
            root,
            relative_path,
            symbol.get("lineno", 1),
            symbol.get("end_lineno", symbol.get("lineno", 1)),
            max_lines=max_source_lines,
        )

        return result

    result["definition"] = {
        "kind": definition["kind"],
        "name": definition["name"],
        "qualified_name": definition["qualified_name"],
        "file": definition["file"],
        "lineno": definition["lineno"],
        "end_lineno": definition["end_lineno"],
    }

    result["source"] = read_source_range(
        root,
        definition["file"],
        definition["lineno"],
        definition["end_lineno"],
        max_lines=max_source_lines,
    )

    # 只有函数才直接构建函数调用关系
    if definition["kind"] == "function":

        related = get_related_calls(
            root,
            definition,
            definitions,
            call_sites,
            max_source_lines=max_source_lines,
        )

        result.update(related)

    return result


def build_repository_context(
    repository_path: str | Path,
    max_diff_chars: int = DEFAULT_MAX_DIFF_CHARS,
    max_source_lines: int = DEFAULT_MAX_SOURCE_LINES,
) -> dict:
    """构建整个仓库的结构化代码变更上下文。"""

    root = Path(repository_path).expanduser().resolve()

    if not root.is_dir():
        raise NotADirectoryError(
            f"Repository path does not exist: {root}"
        )

    if max_diff_chars <= 0:
        raise ValueError(
            "max_diff_chars must be greater than 0"
        )

    if max_source_lines <= 0:
        raise ValueError(
            "max_source_lines must be greater than 0"
        )

    # 1. 分析 Git 变更和 AST 影响范围
    change_analysis = analyze_repository_changes(
        root
    )

    # 2. 分析整个仓库的函数调用关系
    dependency_analysis = analyze_repository_dependencies(
        root
    )

    definitions = dependency_analysis["definitions"]
    call_sites = dependency_analysis["call_sites"]

    files = []

    changed_symbol_count = 0
    upstream_count = 0
    downstream_count = 0

    for file_info in change_analysis["files"]:
        file_info: dict

        relative_path = file_info["path"]

        # 3. 获取 Git Diff
        diff = get_file_diff(
            root,
            relative_path,
        )

        diff_truncated = len(diff) > max_diff_chars

        if diff_truncated:
            diff = diff[:max_diff_chars]

        # 4. 分析变更涉及的函数和类
        symbol_contexts = []

        for version, field in (
            ("new", "new_affected_symbols"),
            ("old", "old_affected_symbols"),
        ):

            for symbol in file_info.get(field, []):

                context = analyze_changed_symbol(
                    root,
                    relative_path,
                    symbol,
                    version,
                    definitions,
                    call_sites,
                    max_source_lines=max_source_lines,
                )



                symbol_contexts.append(context)

                changed_symbol_count += 1

                upstream_count += len(
                    context["upstream_callers"]
                )

                downstream_count += len(
                    context["downstream_dependencies"]
                )

        files.append({
            "path": relative_path,
            "status": file_info["status"],
            "analysis_status": file_info["analysis_status"],

            "changed_lines": {
                "old": file_info.get(
                    "old_changed_lines", []
                ),
                "new": file_info.get(
                    "new_changed_lines", []
                ),
            },

            "diff": diff,
            "diff_truncated": diff_truncated,

            "symbols": symbol_contexts,

            "parse_errors": file_info.get(
                "parse_errors"
            ),
        })

    return {
        "repository": change_analysis["repository"],

        "summary": {
            "total_changed_file_count": len(files),

            "python_file_count": sum(
                item["analysis_status"] == "ok"
                for item in files
            ),

            "changed_symbol_count": changed_symbol_count,

            "upstream_relation_count": upstream_count,

            "downstream_relation_count": downstream_count,

            "parse_error_file_count": (
                change_analysis["summary"][
                    "parse_error_file_count"
                ]
            ),
        },

        "dependency_summary": (
            dependency_analysis["summary"]
        ),

        "files": files,
    }