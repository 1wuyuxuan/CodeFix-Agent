
from pathlib import Path
from typing import Any

from app.services.prompt_builder import (
    build_repository_diagnosis_prompt,
)
from app.services.llm_client import LLMClient
from app.services.change_analyzer import (
    analyze_repository_changes,
)
from app.services.diagnosis_parser import (
    parse_diagnosis_response,
)
from app.services.bug_validator import (
    validate_diagnosis,
)


def _build_changed_line_map(
    change_result: dict,
) -> dict[str, set[int]]:
    """构建文件路径与新增、修改行号的映射。"""

    changed_line_map = {}

    for file_info in change_result.get("files", []):
        file_info: dict

        # 只处理成功完成变更分析的文件
        if file_info.get("analysis_status") != "ok":
            continue

        file_path: str = file_info["path"]

        relative_path = Path(
            file_path.replace("\\", "/")
        ).as_posix()

        changed_lines = file_info.get(
            "new_changed_lines"
        ) or []

        changed_line_map[relative_path] = {
            int(line)
            for line in changed_lines
        }

    return changed_line_map


def diagnose_repository(
    repository_path: str | Path,
    llm_client: LLMClient | None = None,
    max_chars: int = 30000,
    max_tokens: int = 4096,
    problem_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """分析代码仓库变更，调用 LLM 诊断 Bug 并进行静态验证。"""

    root = Path(
        repository_path
    ).expanduser().resolve()

    if not root.is_dir():
        raise NotADirectoryError(
            f"Repository directory does not exist: {root}"
        )

    # 1. 分析 Git 代码变更
    change_result = analyze_repository_changes(
        root
    )

    changed_line_map = _build_changed_line_map(
        change_result
    )

    # 2. 构建诊断 Prompt
    if problem_context is None:

        # 兼容原有的仓库变更诊断模式
        prompt_result = build_repository_diagnosis_prompt(
            root,
            max_chars=max_chars,
        )

    else:

        # 新增问题驱动诊断模式
        prompt_result = build_repository_diagnosis_prompt(
            root,
            max_chars=max_chars,
            problem_context=problem_context,
        )

    system_prompt = prompt_result["system_prompt"]
    user_prompt = prompt_result["user_prompt"]

    # 3. 初始化 LLM Client
    owns_client = llm_client is None

    if owns_client:
        client = LLMClient()
    else:
        client = llm_client

    try:
        # 4. 调用 DeepSeek 进行 Bug 诊断
        response = client.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            temperature=0.1,
        )

    finally:
        # 5. 释放自行创建的客户端资源
        if owns_client:
            client.close()

    # 6. 解析 LLM 返回结果
    diagnosis = parse_diagnosis_response(
        response.content
    )

    # 7. 对诊断结果进行静态验证
    validated_diagnosis = validate_diagnosis(
        diagnosis=diagnosis,
        repository_path=root,
        changed_line_map=changed_line_map,
        require_changed_line=problem_context is None,
    )

    # 8. 统计验证结果
    validation_counts = {}

    for finding in validated_diagnosis.findings:
        status = finding.validation_status

        validation_counts[status] = (
            validation_counts.get(status, 0) + 1
        )

    # 9. 整理最终结果
    return {
        "repository_path": str(root),

        # 结构化诊断结果
        "diagnosis": validated_diagnosis.model_dump(
            mode="json"
        ),

        # 保留 DeepSeek 原始输出，方便调试
        "raw_llm_response": response.content,

        # Prompt 统计信息
        "prompt_metadata": prompt_result.get(
            "metadata", {}
        ),

        # LLM 调用统计信息
        "llm_metadata": {
            "model": response.model,
            "request_id": response.request_id,
            "prompt_tokens": response.prompt_tokens,
            "completion_tokens": response.completion_tokens,
            "total_tokens": response.total_tokens,
            "finish_reason": response.finish_reason,
            "latency_ms": response.latency_ms,
        },

        # Git 变更统计信息
        "change_metadata": change_result.get(
            "summary", {}
        ),

        # Bug 验证统计信息
        "validation_summary": {
            "total_findings": len(
                validated_diagnosis.findings
            ),
            "status_counts": validation_counts,
        },
    }
