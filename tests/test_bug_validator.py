
from pathlib import Path

from app.schemas.diagnosis import RepositoryDiagnosis
from app.services.bug_validator import validate_diagnosis


def make_diagnosis(
    relative_path: str,
    line: int,
    evidence: str,
):
    """构造测试用的诊断结果。"""

    data = {
        "overall_assessment": "测试诊断",
        "findings": [
            {
                "title": "测试问题",
                "severity": "low",
                "bug_type": "测试",
                "file": relative_path,
                "line": line,
                "description": "测试诊断验证",
                "evidence": evidence,
                "confidence": 0.8,
            }
        ],
        "test_recommendations": [],
        "summary": "测试",
    }

    return RepositoryDiagnosis.model_validate(data)


def create_test_file(root: Path):
    """创建用于验证的 Python 文件。"""

    file_path = root / "app" / "sample.py"
    file_path.parent.mkdir(parents=True, exist_ok=True)

    file_path.write_text(
        "x = 1\n"
        "def target():\n"
        "    return x\n",
        encoding="utf-8",
    )

    return file_path


def test_path_traversal_rejected(tmp_path):
    """测试路径穿越被拒绝。"""

    diagnosis = make_diagnosis(
        "../outside.py",
        1,
        "test",
    )

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
    )

    finding = result.findings[0]

    assert finding.validation_status == "rejected"


def test_valid_code_evidence(tmp_path):
    """测试正确代码证据能够匹配。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "def target():",
    )

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
    )

    finding = result.findings[0]

    assert any(
        "代码证据" in message and "匹配成功" in message
        for message in finding.validation_messages
    )


def test_line_out_of_range(tmp_path):
    """测试报告行号超出文件范围。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        999,
        "def target():",
    )

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
    )

    finding = result.findings[0]

    assert finding.validation_status == "needs_review"

    assert any(
        "超出文件范围" in message
        for message in finding.validation_messages
    )


def test_evidence_mismatch(tmp_path):
    """测试错误代码证据。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "THIS_CODE_DOES_NOT_EXIST_12345",
    )

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
    )

    finding = result.findings[0]

    assert finding.validation_status == "needs_review"

    assert any(
        "未能" in message and "代码证据" in message
        for message in finding.validation_messages
    )


def test_changed_line_detection(tmp_path):
    """测试 Git 变更行号识别。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "def target():",
    )

    changed_line_map = {
        "app/sample.py": {2}
    }

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
        changed_line_map,
    )

    finding = result.findings[0]

    assert any(
        "属于本次新增或修改" in message
        for message in finding.validation_messages
    )
