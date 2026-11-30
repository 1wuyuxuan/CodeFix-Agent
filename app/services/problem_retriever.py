
import re
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.crud.repository import get_repository
from app.crud.code_file import get_all_code_files
from app.services.dependency_analyzer import (
    analyze_repository_dependencies,
)


# ============================
# 1. 基础配置
# ============================

STOP_WORDS = {
    "the", "and", "for", "with", "from",
    "this", "that", "when", "where", "what",
    "which", "there", "their", "have", "has",
    "was", "were", "are", "is", "not",
    "can", "could", "should", "would",
    "please", "code", "file", "function",
    "problem", "issue", "bug", "error",
    "app", "apps", "py",
    "test", "tests", "testing",
    "files", "currently",
    "modify", "modified", "any",
    "it", "its", "in", "do",
    "does", "did", "should",
    "would", "will", "also",
    "return", "returns", "value",
}


# ============================
# 2. 提取检索关键词
# ============================

def _extract_search_terms(
    problem_description: str,
    keywords: list[str] | None = None,
) -> list[str]:
    """从问题描述和补充关键词中提取检索词。"""

    raw_terms = []

    if keywords:
        raw_terms.extend(keywords)

    # 提取英文单词和代码标识符
    raw_terms.extend(
        re.findall(
            r"[A-Za-z][A-Za-z0-9_]*",
            problem_description,
        )
    )

    # 保留连续中文词组，用于匹配源码注释等内容
    raw_terms.extend(
        re.findall(
            r"[\u4e00-\u9fff]{2,}",
            problem_description,
        )
    )

    result = []
    seen = set()

    for raw_term in raw_terms:

        if not isinstance(raw_term, str):
            continue

        # 保留用户明确提供的相对文件路径
        normalized_path = raw_term.strip().replace(
            "\\", "/"
        )

        if re.fullmatch(
            r"(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+",
            normalized_path,
        ):
            term = normalized_path.casefold()

            if term not in seen:
                result.append(term)
                seen.add(term)

            continue

        # 拆分驼峰命名
        normalized = re.sub(
            r"([a-z0-9])([A-Z])",
            r"\1 \2",
            raw_term,
        )

        parts = re.split(
            r"[^A-Za-z0-9_\u4e00-\u9fff]+",
            normalized,
        )

        for part in parts:

            term = part.strip().lower()

            if len(term) < 2:
                continue

            if term in STOP_WORDS:
                continue

            if term not in seen:
                result.append(term)
                seen.add(term)

    return result


# ============================
# 3. 安全读取仓库源码
# ============================

def _read_repository_file(
    root: Path,
    relative_path: str,
) -> str:
    """读取仓库文件，并防止访问仓库外部路径。"""

    normalized_path = relative_path.replace("\\", "/")

    target = (
        root / Path(normalized_path)
    ).resolve()

    try:
        target.relative_to(root)

    except ValueError:
        return ""

    if not target.is_file():
        return ""

    try:
        return target.read_text(
            encoding="utf-8-sig",
            errors="replace",
        )

    except OSError:
        return ""

def _contains_search_term(
    text: str,
    term: str,
) -> bool:
    """判断文本是否包含有效的检索词。"""

    normalized_text = str(text or "").casefold()
    normalized_term = term.strip().casefold()

    if not normalized_term:
        return False

    # 英文标识符采用完整单词匹配
    if re.fullmatch(
        r"[a-z_][a-z0-9_]*",
        normalized_term,
    ):
        pattern = (
            rf"(?<![a-z0-9])"
            rf"{re.escape(normalized_term)}"
            rf"(?![a-z0-9])"
        )

        return re.search(
            pattern,
            normalized_text,
        ) is not None

    # 中文关键词保留短语包含匹配
    return normalized_term in normalized_text

# ============================
# 4. 计算文件相关性
# ============================

def _score_indexed_file(
    record: Any,
    source: str,
    terms: list[str],
) -> tuple[int, list[str]]:
    """根据文件路径、符号、导入和源码计算相关性。"""

    path_text = (
        str(record.relative_path or "")
        .replace("\\", "/")
        .casefold()
        .removeprefix("./")
    )

    symbols_text = str(
        record.symbols or []
    ).lower()

    imports_text = str(
        record.imports or []
    ).lower()

    source_text = source.lower()

    score = 0
    matched_terms = []

    for term in terms:

        term_matched = False

        normalized_term = (
            term.strip()
            .replace("\\", "/")
            .casefold()
            .removeprefix("./")
        )

        # 显式文件路径完全匹配
        if "/" in normalized_term:

            if path_text == normalized_term:
                score += 20
                matched_terms.append(term)

            continue

        if _contains_search_term(path_text, term):
            score += 6
            term_matched = True

        if _contains_search_term(symbols_text, term):
            score += 5
            term_matched = True

        if _contains_search_term(imports_text, term):
            score += 3
            term_matched = True

        if _contains_search_term(source_text, term):
            score += 1
            term_matched = True

        if term_matched:
            matched_terms.append(term)

    return score, matched_terms


# ============================
# 5. 提取函数完整源码
# ============================

def _extract_definition_source(
    root: Path,
    definition: dict,
    source_cache: dict[str, str],
    max_source_chars: int = 8000,
) -> str:
    """根据 AST 行号提取函数或类的源码。"""

    relative_path = str(
        definition.get("file", "")
    ).replace("\\", "/")

    if relative_path not in source_cache:

        source_cache[relative_path] = (
            _read_repository_file(
                root,
                relative_path,
            )
        )

    source = source_cache[relative_path]

    if not source:
        return ""

    lines = source.splitlines()

    start = definition.get("lineno")
    end = definition.get("end_lineno")

    if not isinstance(start, int) or start < 1:
        return ""

    if not isinstance(end, int):
        end = start

    start = min(start, len(lines))
    end = min(max(end, start), len(lines))

    excerpt = "\n".join(
        lines[start - 1:end]
    )

    if len(excerpt) > max_source_chars:
        excerpt = (
            excerpt[:max_source_chars]
            + "\n...[source truncated]"
        )

    return excerpt


# ============================
# 6. 定义统一的函数标识
# ============================

def _definition_key(
    definition: dict,
) -> tuple[str, str]:
    """使用文件路径和限定名称唯一标识函数。"""

    file_path = str(
        definition.get("file", "")
    ).replace("\\", "/")

    qualified_name = (
        definition.get("qualified_name")
        or definition.get("name")
        or ""
    )

    return file_path, qualified_name


# ============================
# 7. 问题驱动代码检索
# ============================

def retrieve_problem_context(
    db: Session,
    repository_id: int,
    problem_description: str,
    keywords: list[str] | None = None,
    max_files: int = 8,
    max_functions: int = 20,
    max_related_functions: int = 20,
) -> dict[str, Any]:
    """
    根据用户描述检索相关代码和函数调用关系。

    1. 获取仓库信息。
    2. 获取数据库代码索引。
    3. 根据问题描述筛选相关文件。
    4. 利用 AST 分析定位候选函数。
    5. 获取候选函数的上下游关系。
    6. 提取相关函数源码。
    """

    # 1. 检查输入
    if (
        not isinstance(problem_description, str)
        or not problem_description.strip()
    ):
        raise ValueError(
            "Problem description cannot be empty"
        )

    if min(
        max_files,
        max_functions,
        max_related_functions,
    ) < 1:
        raise ValueError(
            "Retrieval limits must be greater than 0"
        )

    # 2. 获取仓库
    repository = get_repository(
        db,
        repository_id,
    )

    if repository is None:
        raise ValueError(
            f"Repository {repository_id} not found"
        )

    if not repository.local_path:
        raise ValueError(
            "Repository local_path is not configured"
        )

    root = Path(
        repository.local_path
    ).expanduser().resolve()

    if not root.is_dir():
        raise NotADirectoryError(str(root))

    # 3. 提取检索关键词
    search_terms = _extract_search_terms(
        problem_description,
        keywords,
    )

    if not search_terms:
        raise ValueError(
            "No searchable keywords were extracted"
        )

    # 4. 获取数据库索引
    indexed_files = get_all_code_files(
        db,
        repository_id,
    )

    source_cache = {}

    file_candidates = []

    for record in indexed_files:

        # 当前版本只处理 Python 文件
        if (
            record.language != "python"
            and not record.relative_path.lower().endswith(".py")
        ):
            continue

        relative_path = record.relative_path.replace(
            "\\", "/"
        )

        source = _read_repository_file(
            root,
            relative_path,
        )

        source_cache[relative_path] = source

        score, matched_terms = _score_indexed_file(
            record,
            source,
            search_terms,
        )

        if score <= 0:
            continue

        file_candidates.append({
            "file": relative_path,
            "score": score,
            "matched_keywords": matched_terms,
            "language": record.language,
            "symbols": [
                item.get("name")
                for item in (record.symbols or [])
                if isinstance(item, dict)
                and item.get("name")
            ],
        })

    # 5. 按相关性选择文件
    file_candidates.sort(
        key=lambda item: item["score"],
        reverse=True,
    )

    matched_files = file_candidates[:max_files]

    selected_file_paths = {
        item["file"]
        for item in matched_files
    }

    # 没有找到相关文件时直接返回
    if not matched_files:
        return {
            "repository_id": repository_id,
            "repository_path": str(root),
            "problem_description": problem_description,
            "search_terms": search_terms,
            "matched_files": [],
            "candidate_functions": [],
            "related_functions": [],
            "retrieval_summary": {
                "indexed_file_count": len(indexed_files),
                "matched_file_count": 0,
                "candidate_function_count": 0,
                "related_function_count": 0,
            },
        }

    # 6. 分析整个仓库的函数调用关系
    dependency_result = analyze_repository_dependencies(
        root
    )

    definitions = dependency_result.get(
        "definitions",
        [],
    )

    call_sites = dependency_result.get(
        "call_sites",
        [],
    )

    definitions_by_key = {
        _definition_key(item): item
        for item in definitions
    }

    # 7. 筛选候选函数
    file_score_map = {
        item["file"]: item["score"]
        for item in matched_files
    }

    candidate_map = {}

    for definition in definitions:

        if definition.get("kind") != "function":
            continue

        key = _definition_key(definition)

        file_path = key[0]

        if file_path not in selected_file_paths:
            continue

        source = _extract_definition_source(
            root,
            definition,
            source_cache,
        )

        name_text = " ".join([
            str(definition.get("name", "")),
            str(definition.get("qualified_name", "")),
            str(definition.get("parent_class", "")),
        ]).lower()

        source_text = source.lower()

        score = file_score_map[file_path] * 0.1

        function_name = str(
            definition.get("name", "")
        ).casefold()

        qualified_name = str(
            definition.get("qualified_name", "")
        ).casefold()

        function_identifiers = {
            function_name,
            qualified_name,
        }

        for term in search_terms:

            normalized_term = term.casefold()

            # 1. 函数名称完全匹配，给予最高分
            if normalized_term in function_identifiers:
                score += 10

            # 2. 函数名称包含独立标识符
            elif _contains_search_term(name_text, term):
                score += 5

            # 3. 函数源码包含检索词
            elif _contains_search_term(source_text, term):
                score += 1

        candidate_map[key] = {
            "kind": "function",
            "name": definition.get("name"),
            "qualified_name": definition.get(
                "qualified_name"
            ),
            "file": file_path,
            "lineno": definition.get("lineno"),
            "end_lineno": definition.get("end_lineno"),
            "parent_class": definition.get("parent_class"),
            "is_async": definition.get("is_async", False),
            "score": round(score, 2),
            "source": source,
            "callers": set(),
            "callees": set(),
        }

    candidate_functions = sorted(
        candidate_map.values(),
        key=lambda item: item["score"],
        reverse=True,
    )[:max_functions]

    candidate_keys = {
        _definition_key(item)
        for item in candidate_functions
    }

    # 8. 分析上下游函数关系
    related_map = {}

    for call in call_sites:

        caller_key = (
            str(call.get("caller_file", "")).replace("\\", "/"),
            call.get("caller_qualified_name", ""),
        )

        targets = call.get(
            "candidate_targets",
            [],
        )

        for target in targets:

            target_key = _definition_key(target)

            # 当前候选函数调用其他函数
            if caller_key in candidate_keys:

                target_definition = definitions_by_key.get(
                    target_key
                )

                if target_definition is not None:

                    candidate_map[caller_key]["callees"].add(
                        target_key[1]
                    )

                    if target_key not in candidate_keys:

                        if target_key not in related_map:
                            related_map[target_key] = {
                                "definition": target_definition,
                                "relations": set(),
                                "related_to": set(),
                            }

                        related_map[target_key]["relations"].add(
                            "callee"
                        )

                        related_map[target_key]["related_to"].add(
                            caller_key[1]
                        )

            # 其他函数调用当前候选函数
            if target_key in candidate_keys:

                caller_definition = definitions_by_key.get(
                    caller_key
                )

                if caller_definition is not None:

                    candidate_map[target_key]["callers"].add(
                        caller_key[1]
                    )

                    if caller_key not in candidate_keys:

                        if caller_key not in related_map:
                            related_map[caller_key] = {
                                "definition": caller_definition,
                                "relations": set(),
                                "related_to": set(),
                            }

                        related_map[caller_key]["relations"].add(
                            "caller"
                        )

                        related_map[caller_key]["related_to"].add(
                            target_key[1]
                        )

    # 9. 整理候选函数
    final_candidates = []

    for item in candidate_functions:

        final_candidates.append({
            **{
                key: value
                for key, value in item.items()
                if key not in {"callers", "callees"}
            },
            "callers": sorted(item["callers"]),
            "callees": sorted(item["callees"]),
        })

    # 10. 整理关联函数
    related_functions = []

    for key, item in related_map.items():

        definition = item["definition"]

        related_functions.append({
            "name": definition.get("name"),
            "qualified_name": definition.get(
                "qualified_name"
            ),
            "file": definition.get("file"),
            "lineno": definition.get("lineno"),
            "end_lineno": definition.get("end_lineno"),
            "relations": sorted(item["relations"]),
            "related_to": sorted(item["related_to"]),
            "source": _extract_definition_source(
                root,
                definition,
                source_cache,
            ),
        })

    related_functions = related_functions[
        :max_related_functions
    ]

    # 11. 返回结构化检索结果
    return {
        "repository_id": repository_id,
        "repository_path": str(root),
        "problem_description": problem_description,
        "search_terms": search_terms,
        "matched_files": matched_files,
        "candidate_functions": final_candidates,
        "related_functions": related_functions,
        "retrieval_summary": {
            "indexed_file_count": len(indexed_files),
            "matched_file_count": len(matched_files),
            "candidate_function_count": len(
                final_candidates
            ),
            "related_function_count": len(
                related_functions
            ),
        },
    }
