
import pytest

from app.services.prompt_builder import (
    build_diagnosis_prompt,
    truncate_text,
)


def make_context():
    """构造模拟的代码仓库上下文。"""

    return {
        "repository": {
            "name": "CodeFix-Agent",
        },
        "summary": {
            "total_changed_file_count": 1,
            "python_file_count": 1,
        },
        "dependency_summary": {},
        "files": [
            {
                "path": "app/sample.py",
                "status": "modified",
                "analysis_status": "ok",
                "diff": (
                    "@@ -1,2 +1,2 @@\n"
                    "-return 0\n"
                    "+return 1\n"
                ),
                "diff_truncated": False,
                "symbols": [
                    {
                        "version": "current",
                        "symbol": {
                            "name": "target",
                            "type": "function",
                            "lineno": 2,
                        },
                        "definition": {
                            "qualified_name": "target",
                            "file": "app/sample.py",
                            "lineno": 2,
                            "end_lineno": 3,
                        },
                        "source": {
                            "start_line": 2,
                            "end_line": 3,
                            "content": (
                                "def target():\n"
                                "    return 1"
                            ),
                        },
                        "upstream_callers": [],
                        "downstream_dependencies": [],
                    }
                ],
            }
        ],
    }


def test_truncate_text_normal():
    text, truncated = truncate_text(
        "Hello World",
        20,
    )

    assert text == "Hello World"
    assert truncated is False


def test_truncate_text_exceeds_limit():
    text, truncated = truncate_text(
        "Hello World",
        5,
    )

    assert text == "Hello"
    assert truncated is True


def test_build_diagnosis_prompt_success():
    context = make_context()

    result = build_diagnosis_prompt(context)

    assert result["system_prompt"]
    assert result["user_prompt"]

    assert "CodeFix-Agent" in result["user_prompt"]
    assert "app/sample.py" in result["user_prompt"]
    assert "target" in result["user_prompt"]

    metadata = result["metadata"]

    assert metadata["included_symbol_count"] == 1
    assert metadata["included_file_count"] == 1
    assert metadata["input_char_count"] == len(
        result["user_prompt"]
    )


def test_build_diagnosis_prompt_respects_max_chars():
    context = make_context()

    result = build_diagnosis_prompt(
        context,
        max_chars=1000,
    )

    assert len(result["user_prompt"]) <= 1000


def test_build_diagnosis_prompt_rejects_small_max_chars():
    with pytest.raises(ValueError):
        build_diagnosis_prompt(
            make_context(),
            max_chars=999,
        )


@pytest.mark.parametrize(
    "parameter",
    [
        "max_files",
        "max_symbols",
        "max_related_definitions",
        "max_diff_chars_per_file",
        "max_source_chars",
    ],
)
def test_build_diagnosis_prompt_rejects_invalid_limits(
    parameter,
):
    with pytest.raises(ValueError):
        build_diagnosis_prompt(
            make_context(),
            **{parameter: 0},
        )


def test_build_diagnosis_prompt_repository_change_mode():
    """测试仓库变更诊断模式的提示词。"""

    result = build_diagnosis_prompt(
        make_context(),
    )

    system_prompt = result["system_prompt"]
    user_prompt = result["user_prompt"]

    assert "当前诊断模式：仓库变更诊断" in system_prompt

    assert "能够合理判断问题" in system_prompt
    assert "由本次修改引入时" in system_prompt
    assert "不要将原有代码中的问题误判为本次修改引入的问题" in system_prompt

    assert "判断本次修改是否引入了新的 Bug" in user_prompt

    assert "当前诊断模式：问题驱动诊断" not in system_prompt


def test_build_diagnosis_prompt_problem_driven_mode():
    """测试问题驱动诊断模式的提示词。"""

    result = build_diagnosis_prompt(
        make_context(),
        problem_context={
            "description": "函数返回结果不符合预期"
        },
    )

    system_prompt = result["system_prompt"]
    user_prompt = result["user_prompt"]

    assert "当前诊断模式：问题驱动诊断" in system_prompt

    assert "可以报告在本次 Git 修改之前就已经存在的 Bug" in system_prompt

    assert "根据用户描述和仓库当前代码" in user_prompt

    assert "当前诊断模式：仓库变更诊断" not in system_prompt


def test_build_diagnosis_prompt_empty_problem_context():
    """测试空问题上下文仍然进入问题驱动诊断模式。"""

    result = build_diagnosis_prompt(
        make_context(),
        problem_context={},
    )

    assert "当前诊断模式：问题驱动诊断" in (
        result["system_prompt"]
    )

    assert "当前诊断模式：仓库变更诊断" not in (
        result["system_prompt"]
    )


def test_build_diagnosis_prompt_modes_are_isolated():
    """测试两种诊断模式不会混入对方的专属指令。"""

    repository_result = build_diagnosis_prompt(
        make_context(),
    )

    problem_result = build_diagnosis_prompt(
        make_context(),
        problem_context={
            "description": "函数运行结果异常"
        },
    )

    repository_system = repository_result["system_prompt"]
    problem_system = problem_result["system_prompt"]

    # 仓库变更模式
    assert "重点分析本次 Git 修改涉及的代码" in (
        repository_system
    )

    assert "可以报告在本次 Git 修改之前就已经存在的 Bug" not in (
        repository_system
    )

    # 问题驱动模式
    assert "以用户描述的问题为主要分析目标" in (
        problem_system
    )

    assert "只有能够确认由本次修改引入的问题" not in (
        problem_system
    )
