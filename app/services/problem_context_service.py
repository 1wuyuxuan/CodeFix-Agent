
from typing import Any

from sqlalchemy.orm import Session

from app.services.query_understanding import (
    understand_problem_query,
)
from app.services.problem_retriever import (
    retrieve_problem_context,
)
from app.services.llm_client import LLMClient


def _merge_keywords(
    search_terms: list[str],
    identifier_hints: list[str],
) -> list[str]:
    """合并查询关键词和代码标识符，并去重。"""

    result = []
    seen = set()

    for group in (
        search_terms,
        identifier_hints,
    ):
        for item in group:

            if not isinstance(item, str):
                continue

            term = item.strip()

            if not term:
                continue

            key = term.casefold()

            if key in seen:
                continue

            result.append(term)
            seen.add(key)

    return result


def retrieve_problem_context_with_understanding(
    db: Session,
    repository_id: int,
    problem_description: str,
    llm_client: LLMClient | None = None,
    max_files: int = 8,
    max_functions: int = 20,
    max_related_functions: int = 20,
    max_query_tokens: int = 1024,
) -> dict[str, Any]:
    """
    整合用户问题理解与代码检索。

    1. 使用 LLM 理解用户问题。
    2. 提取检索关键词和代码标识符。
    3. 合并关键词并去重。
    4. 调用代码检索器。
    5. 整理统一的问题上下文。
    """

    # 1. 理解用户问题
    understanding_result = understand_problem_query(
        problem_description=problem_description,
        llm_client=llm_client,
        max_tokens=max_query_tokens,
    )

    # 2. 合并检索关键词和代码标识符
    search_terms = understanding_result.get(
        "search_terms",
        [],
    )

    identifier_hints = understanding_result.get(
        "identifier_hints",
        [],
    )

    merged_keywords = _merge_keywords(
        search_terms,
        identifier_hints,
    )

    # 3. 检索相关代码
    retrieval_result = retrieve_problem_context(
        db=db,
        repository_id=repository_id,
        problem_description=problem_description,
        keywords=merged_keywords,
        max_files=max_files,
        max_functions=max_functions,
        max_related_functions=max_related_functions,
    )

    # 4. 获取检索统计信息
    retrieval_summary = retrieval_result.get(
        "retrieval_summary",
        {},
    )

    # 5. 整理统一结果
    return {
        "repository_id": repository_id,

        "problem_description": problem_description,

        "problem_summary": understanding_result[
            "problem_summary"
        ],

        # 保留原始查询理解结果
        "query_understanding": understanding_result,

        # 实际传递给检索器的关键词
        "search_terms": merged_keywords,

        # 完整代码检索结果
        "retrieval": retrieval_result,

        # 整体处理统计
        "pipeline_summary": {
            "search_keyword_count": len(
                merged_keywords
            ),

            "matched_file_count": (
                retrieval_summary.get(
                    "matched_file_count",
                    0,
                )
            ),

            "candidate_function_count": (
                retrieval_summary.get(
                    "candidate_function_count",
                    0,
                )
            ),

            "related_function_count": (
                retrieval_summary.get(
                    "related_function_count",
                    0,
                )
            ),
        },
    }
