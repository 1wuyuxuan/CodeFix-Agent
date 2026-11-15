
from pathlib import Path

import pytest

from app.services.context_builder import (
    read_source_range,
    match_definition,
    get_related_calls,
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



def test_read_source_range_drive_relative_path(tmp_path):
    """测试带盘符的相对路径被拒绝。"""

    result = read_source_range(
        tmp_path,
        "C:outside.py",
        1,
        1,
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


def test_match_definition_normalizes_path_separator():
    """测试不同路径分隔符能够正确匹配。"""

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
            "file": r"app\test.py",
            "lineno": 10,
            "end_lineno": 20,
            "qualified_name": "foo",
        }
    ]

    result = match_definition(
        symbol,
        "app/test.py",
        definitions,
    )

    assert result is not None
    assert result["qualified_name"] == "foo"


def test_get_related_calls_preserves_multiple_calls(tmp_path):
    """测试同一个调用者多次调用目标函数时保留全部调用位置。"""

    # 创建测试源码
    file_path = tmp_path / "app" / "sample.py"
    file_path.parent.mkdir(parents=True, exist_ok=True)

    file_path.write_text(
        "def caller():\n"
        "    target()\n"
        "    target()\n"
        "\n"
        "def target():\n"
        "    return True\n",
        encoding="utf-8",
    )

    # 定义函数信息
    definitions = [
        {
            "kind": "function",
            "name": "caller",
            "qualified_name": "caller",
            "file": "app/sample.py",
            "lineno": 1,
            "end_lineno": 3,
        },
        {
            "kind": "function",
            "name": "target",
            "qualified_name": "target",
            "file": "app/sample.py",
            "lineno": 5,
            "end_lineno": 6,
        },
    ]

    # 模拟两次函数调用
    call_sites = [
        {
            "caller_file": "app/sample.py",
            "caller_qualified_name": "caller",
            "call_name": "target",
            "lineno": 2,
            "candidate_targets": [
                {
                    "file": "app/sample.py",
                    "qualified_name": "target",
                }
            ],
            "resolution_method": "same_file",
        },
        {
            "caller_file": "app/sample.py",
            "caller_qualified_name": "caller",
            "call_name": "target",
            "lineno": 3,
            "candidate_targets": [
                {
                    "file": "app/sample.py",
                    "qualified_name": "target",
                }
            ],
            "resolution_method": "same_file",
        },
    ]

    result = get_related_calls(
        root=tmp_path,
        definition=definitions[1],
        definitions=definitions,
        call_sites=call_sites,
    )

    # 同一个调用者只保留一份
    assert len(result["upstream_callers"]) == 1

    caller = result["upstream_callers"][0]

    assert caller["qualified_name"] == "caller"

    # 保留两次调用的位置
    assert [
        item["lineno"]
        for item in caller["call_sites"]
    ] == [2, 3]

    # 兼容旧字段
    assert caller["call_name"] == "target"
    assert caller["call_lineno"] == 2
