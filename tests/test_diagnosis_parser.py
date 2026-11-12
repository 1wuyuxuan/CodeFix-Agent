
import json

import pytest

from app.services.diagnosis_parser import (
    DiagnosisParserError,
    extract_json_object,
    parse_diagnosis_response,
)


def valid_diagnosis_data():
    """构造合法的诊断数据。"""

    return {
        "overall_assessment": "代码整体运行正常。",
        "findings": [
            {
                "title": "路径校验风险",
                "severity": "medium",
                "bug_type": "路径安全",
                "file": "app/services/example.py",
                "line": 10,
                "description": "路径校验存在潜在风险。",
                "evidence": "file_path.relative_to(root)",
                "root_cause": "路径未规范化。",
                "suggested_fix": "统一使用 resolve()。",
                "confidence": 0.85,
            }
        ],
        "test_recommendations": [
            "增加路径穿越测试。"
        ],
        "summary": "发现一个潜在问题。",
    }


def test_extract_plain_json():
    """测试直接提取 JSON。"""

    data = valid_diagnosis_data()
    content = json.dumps(data, ensure_ascii=False)

    result = extract_json_object(content)

    assert result == data


def test_extract_markdown_json():
    """测试提取 Markdown 代码块中的 JSON。"""

    data = valid_diagnosis_data()
    content = (
        "以下是诊断结果：\n"
        "```json\n"
        + json.dumps(data, ensure_ascii=False)
        + "\n```\n"
    )

    result = extract_json_object(content)

    assert result == data


def test_extract_json_with_extra_text():
    """测试 JSON 前后存在额外文本。"""

    data = valid_diagnosis_data()

    content = (
        "诊断开始：\n"
        + json.dumps(data, ensure_ascii=False)
        + "\n诊断结束。"
    )

    result = extract_json_object(content)

    assert result == data


@pytest.mark.parametrize(
    "content",
    [
        "",
        "   ",
        "这不是有效的 JSON。",
        "[1, 2, 3]",
    ],
)
def test_extract_invalid_json(content):
    """测试无效内容能够正确抛出异常。"""

    with pytest.raises(DiagnosisParserError):
        extract_json_object(content)


def test_parse_valid_diagnosis():
    """测试正常诊断结果的结构化解析。"""

    data = valid_diagnosis_data()
    content = json.dumps(data, ensure_ascii=False)

    result = parse_diagnosis_response(content)

    assert result.overall_assessment == data["overall_assessment"]
    assert len(result.findings) == 1
    assert result.findings[0].severity == "medium"
    assert result.findings[0].validation_status == "pending"
    assert result.findings[0].validation_messages == []


def test_parse_invalid_schema():
    """测试不符合 Schema 的 JSON。"""

    content = json.dumps(
        {
            "findings": [],
        }
    )

    with pytest.raises(
        DiagnosisParserError,
        match="validation failed",
    ):
        parse_diagnosis_response(content)
