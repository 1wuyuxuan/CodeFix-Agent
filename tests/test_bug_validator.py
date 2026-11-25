import pytest

from pydantic import ValidationError

from pathlib import Path

from app.schemas.diagnosis import RepositoryDiagnosis
from app.services.bug_validator import validate_diagnosis

from app.services.bug_validator import _match_evidence

def make_diagnosis(
    relative_path: str,
    line: int,
    evidence: str,
    confidence: float = 0.8,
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
                "confidence": confidence,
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

    assert finding.repair_eligible is True


def test_repair_not_eligible_without_changed_line_map(tmp_path):
    """没有 Git 变更记录时，不允许自动修复。"""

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

    assert result.findings[0].repair_eligible is False


def test_repair_not_eligible_when_line_not_changed(tmp_path):
    """Bug 行号不属于本次修改时，不允许自动修复。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "def target():",
    )

    changed_line_map = {
        "app/sample.py": {1}
    }

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
        changed_line_map,
    )

    assert result.findings[0].repair_eligible is False


def test_repair_not_eligible_when_confidence_too_low(tmp_path):
    """模型置信度低于 0.8 时，不允许自动修复。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "def target():",
        confidence=0.79,
    )

    changed_line_map = {
        "app/sample.py": {2}
    }

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
        changed_line_map,
    )

    assert result.findings[0].repair_eligible is False


def test_repair_not_eligible_for_non_python_file(tmp_path):
    """非 Python 文件不允许进入当前自动修复流程。"""

    file_path = tmp_path / "app" / "sample.txt"
    file_path.parent.mkdir(parents=True)

    file_path.write_text(
        "def target():\n",
        encoding="utf-8",
    )

    diagnosis = make_diagnosis(
        "app/sample.txt",
        1,
        "def target():",
    )

    changed_line_map = {
        "app/sample.txt": {1}
    }

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
        changed_line_map,
    )

    assert result.findings[0].repair_eligible is False


def test_problem_driven_diagnosis_without_changed_line_map(
    tmp_path,
):
    """问题驱动诊断不要求 Git 变更行号。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "def target():",
    )

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
        require_changed_line=False,
    )

    finding = result.findings[0]

    assert finding.repair_eligible is True

    # 静态验证通过不代表 Bug 已经最终证实
    assert finding.validation_status == "needs_review"

    assert any(
        "问题驱动诊断模式" in message
        for message in finding.validation_messages
    )


@pytest.mark.parametrize(
    "line",
    [0, -1, -5],
)
def test_non_positive_line_number_rejected(line):
    """行号必须大于等于 1。"""

    with pytest.raises(ValidationError):
        make_diagnosis(
            "app/sample.py",
            line,
            "def target():",
        )

def test_problem_driven_diagnosis_allows_unchanged_line(
    tmp_path,
):
    """问题驱动诊断不要求 Bug 行号属于本次 Git 修改。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "def target():",
        confidence=0.9,
    )

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
        changed_line_map={},
        require_changed_line=False,
    )

    finding = result.findings[0]

    assert finding.repair_eligible is True

    assert any(
        "问题驱动诊断模式" in message
        for message in finding.validation_messages
    )


def test_problem_driven_diagnosis_matches_escaped_multiline_evidence(
    tmp_path,
):
    """测试问题驱动诊断能够匹配带转义换行符的证据。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "def target():\\n    return x",
        confidence=0.9,
    )

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
        changed_line_map={},
        require_changed_line=False,
    )

    finding = result.findings[0]

    assert any(
        "代码证据" in message and "匹配成功" in message
        for message in finding.validation_messages
    )

    assert finding.repair_eligible is True


def test_problem_driven_diagnosis_rejects_mismatched_evidence(
    tmp_path,
):
    """问题驱动诊断不能绕过代码证据检查。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "def completely_different_function():",
        confidence=0.95,
    )

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
        require_changed_line=False,
    )

    finding = result.findings[0]

    assert finding.repair_eligible is False

    assert any(
        "未能在报告行号附近找到对应代码证据"
        in message
        for message in finding.validation_messages
    )

def test_problem_driven_diagnosis_matches_escaped_crlf_evidence(
    tmp_path,
):
    """测试兼容转义的 Windows 换行符。"""

    create_test_file(tmp_path)

    diagnosis = make_diagnosis(
        "app/sample.py",
        2,
        "def target():\\r\\n    return x",
        confidence=0.9,
    )

    result = validate_diagnosis(
        diagnosis,
        tmp_path,
        require_changed_line=False,
    )

    finding = result.findings[0]

    assert finding.repair_eligible is True


def test_match_evidence_with_source_and_test_expectations():

    source_lines = [
        "def add(a: int, b: int) -> int:",
        "    return a - b",
    ]

    evidence = """
    example.py 第 1-2 行：

    def add(a: int, b: int) -> int:
        return a - b

    测试期望（tests/test_example.py）：

    assert add(2, 3) == 5
    assert add(-2, -3) == -5
    assert add(0, 3) == 3
    """

    assert _match_evidence(
        lines=source_lines,
        evidence=evidence,
        line=2,
    )
