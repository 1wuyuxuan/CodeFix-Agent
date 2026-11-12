
import json
import re
from typing import Any

from pydantic import ValidationError

from app.schemas.diagnosis import RepositoryDiagnosis


class DiagnosisParserError(ValueError):
    """诊断结果解析异常。"""


def extract_json_object(content: str) -> dict[str, Any]:
    """从 LLM 返回内容中提取 JSON 对象。"""

    if not isinstance(content, str) or not content.strip():
        raise DiagnosisParserError(
            "LLM response content is empty"
        )

    text = content.strip()

    # 1. 优先提取 Markdown JSON 代码块
    code_blocks = re.findall(
        r"```(?:json)?\s*(.*?)```",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    candidates: list[str] = code_blocks + [text]

    decoder = json.JSONDecoder()

    # 2. 尝试解析完整 JSON 或从文本中提取 JSON
    for candidate in candidates:

        candidate = candidate.strip()

        try:
            data = json.loads(candidate)

            if isinstance(data, dict):
                return data

        except json.JSONDecodeError:
            pass

        # 3. 处理 JSON 前后存在额外文本的情况
        for index, char in enumerate(candidate):

            if char != "{":
                continue

            try:
                data, _ = decoder.raw_decode(
                    candidate[index:]
                )

                if isinstance(data, dict):
                    return data

            except json.JSONDecodeError:
                continue

    raise DiagnosisParserError(
        "No valid JSON object found in LLM response"
    )


def parse_diagnosis_response(
    content: str,
) -> RepositoryDiagnosis:
    """解析并验证 LLM 返回的代码诊断结果。"""

    # 1. 提取 JSON
    data = extract_json_object(content)

    # 2. 使用 Pydantic Schema 验证
    try:
        diagnosis = RepositoryDiagnosis.model_validate(
            data
        )



    except ValidationError as exc:
        validation_error: ValidationError = exc

        raise DiagnosisParserError(
            f"Diagnosis data validation failed: "
            f"{validation_error.errors(include_input=False)}"
        ) from exc

    # 3. 返回结构化诊断对象
    return diagnosis
