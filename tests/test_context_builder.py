
import pytest

from app.services.context_builder import (
    read_source_range,
    match_definition,
)


# ==============================
# read_source_range 测试
# ==============================

def test_read_source_range_normal(tmp_path):
    """测试正常读取代码片段。"""

    file = tmp_path / "sample.py"
    file.write_text(
        "line1\nline2\nline3\n",
        encoding="utf-8",
    )

    result = read_source_range(
        tmp_path, "sample.py", 1, 2
    )

    assert result is not None
    assert result["start_line"] == 1
    assert result["end_line"] == 2
    assert result["content"] == "line1\nline2"


def test_read_source_range_path_traversal(tmp_path):
    """测试路径穿越防护。"""

    root = tmp_path / "repo"
    root.mkdir()

    outside = tmp_path / "outside.py"
    outside.write_text("secret", encoding="utf-8")

    result = read_source_range(
        root, "../outside.py", 1, 1
    )

    assert result is None


def test_read_source_range_absolute_path(tmp_path):
    """测试绝对路径访问限制。"""

    file = tmp_path / "sample.py"
    file.write_text("print('hello')", encoding="utf-8")

    result = read_source_range(
        tmp_path, str(file), 1, 1
    )

    assert result is None


def test_read_source_range_max_lines(tmp_path):
    """测试最大代码行数限制。"""

    file = tmp_path / "sample.py"
    file.write_text(
        "line1\nline2\nline3\n",
        encoding="utf-8",
    )

    result = read_source_range(
        tmp_path, "sample.py", 1, 3,
        max_lines=2,
    )

    assert result is not None
    assert result["end_line"] == 2
    assert result["content"] == "line1\nline2"


def test_read_source_range_reversed_range(tmp_path):
    """测试起始行大于结束行。"""

    file = tmp_path / "sample.py"
    file.write_text(
        "line1\nline2\nline3\n",
        encoding="utf-8",
    )

    result = read_source_range(
        tmp_path, "sample.py", 2, 1
    )

    assert result is not None
    assert result["start_line"] == 2
    assert result["end_line"] == 2
    assert result["content"] == "line2"


def test_read_source_range_invalid_max_lines(tmp_path):
    """测试非法最大行数。"""

    file = tmp_path / "sample.py"
    file.write_text("line1\n", encoding="utf-8")

    with pytest.raises(ValueError):
        read_source_range(
            tmp_path, "sample.py", 1, 1,
            max_lines=0,
        )


# ==============================
# match_definition 测试
# ==============================

def test_match_definition_best_overlap():
    """测试多个候选定义中选择重叠最多的定义。"""

    symbol = {
        "type": "function",
        "name": "foo",
        "lineno": 10,
        "end_lineno": 20,
    }

    definitions = [
        {
            "kind": "function",
            "name": "foo",
            "file": "app/test.py",
            "lineno": 10,
            "end_lineno": 12,
            "qualified_name": "foo_a",
        },
        {
            "kind": "function",
            "name": "foo",
            "file": "app/test.py",
            "lineno": 15,
            "end_lineno": 20,
            "qualified_name": "foo_b",
        },
    ]

    result = match_definition(
        symbol, "app/test.py", definitions
    )

    assert result is not None
    assert result["qualified_name"] == "foo_b"


def test_match_definition_no_overlap():
    """测试没有行号重叠时返回 None。"""

    symbol = {
        "type": "function",
        "name": "foo",
        "lineno": 10,
        "end_lineno": 20,
    }

    definitions = [
        {
            "kind": "function",
            "name": "foo",
            "file": "app/test.py",
            "lineno": 30,
            "end_lineno": 40,
        }
    ]

    result = match_definition(
        symbol, "app/test.py", definitions
    )

    assert result is None


def test_match_definition_missing_lineno():
    """测试变更符号缺少起始行号。"""

    symbol = {
        "type": "function",
        "name": "foo",
        "end_lineno": 20,
    }

    definitions = [
        {
            "kind": "function",
            "name": "foo",
            "file": "app/test.py",
            "lineno": 10,
            "end_lineno": 20,
        }
    ]

    result = match_definition(
        symbol, "app/test.py", definitions
    )

    assert result is None


def test_match_definition_type_mismatch():
    """测试符号类型不一致。"""

    symbol = {
        "type": "function",
        "name": "foo",
        "lineno": 10,
        "end_lineno": 20,
    }

    definitions = [
        {
            "kind": "class",
            "name": "foo",
            "file": "app/test.py",
            "lineno": 10,
            "end_lineno": 20,
        }
    ]

    result = match_definition(
        symbol, "app/test.py", definitions
    )

    assert result is None


def test_match_definition_file_mismatch():
    """测试文件路径不一致。"""

    symbol = {
        "type": "function",
        "name": "foo",
        "lineno": 10,
        "end_lineno": 20,
    }

    definitions = [
        {
            "kind": "function",
            "name": "foo",
            "file": "app/other.py",
            "lineno": 10,
            "end_lineno": 20,
        }
    ]

    result = match_definition(
        symbol, "app/test.py", definitions
    )

    assert result is None
