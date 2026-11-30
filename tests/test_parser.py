
import app.services.parser as parser_module


def test_parse_python_code_success():

    result = parser_module.parse_python_code(
        "import os\n\n"
        "def demo():\n"
        "    return 1\n"
    )

    assert result["parse_error"] is None
    assert result["parse_error_type"] is None

    assert result["imports"] == ["os"]

    assert len(result["symbols"]) == 1
    assert result["symbols"][0]["name"] == "demo"


def test_parse_python_code_syntax_error():

    result = parser_module.parse_python_code(
        "def demo(:\n"
        "    return 1\n"
    )

    assert result["symbols"] == []
    assert result["imports"] == []

    assert result["parse_error"] is not None
    assert result["parse_error_type"] == "SyntaxError"


def test_parse_python_code_recursion_error(monkeypatch):

    def raise_recursion_error(*args, **kwargs):
        raise RecursionError("forced parser test")

    monkeypatch.setattr(
        parser_module.ast,
        "parse",
        raise_recursion_error,
    )

    result = parser_module.parse_python_code(
        "def demo():\n"
        "    return 1\n"
    )

    assert result["symbols"] == []
    assert result["imports"] == []

    assert result["parse_error_type"] == "RecursionError"
    assert "forced parser test" in result["parse_error"]


def test_parse_python_code_recursion_error_during_ast_processing(
    monkeypatch,
):

    def raise_recursion_error(node):
        raise RecursionError("forced AST processing test")

    monkeypatch.setattr(
        parser_module,
        "get_function_arguments",
        raise_recursion_error,
    )

    result = parser_module.parse_python_code(
        "def demo():\n"
        "    return 1\n"
    )

    assert result["parse_error_type"] == "RecursionError"
    assert "forced AST processing test" in result["parse_error"]
