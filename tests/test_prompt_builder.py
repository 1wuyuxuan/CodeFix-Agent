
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
