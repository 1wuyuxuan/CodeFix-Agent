
import subprocess

import pytest

from app.services.patch_validator import (
    PatchValidationResult,
    validate_patch,
    validate_reverse_patch,
)


VALID_PATCH = """diff --git a/sample.py b/sample.py
index 1111111..2222222 100644
--- a/sample.py
+++ b/sample.py
@@ -1,2 +1,4 @@
 def calculate_average(total, count):
+    if count == 0:
+        raise ValueError("count cannot be zero")
     return total / count
"""


def create_git_repo(tmp_path, extra_files=None):
    """创建带有初始提交的临时 Git 仓库。"""

    root = tmp_path / "repo"
    root.mkdir()

    subprocess.run(
        ["git", "init", "-q"],
        cwd=root,
        check=True,
        capture_output=True,
    )

    # 固定测试仓库的换行符配置，避免 Windows 自动转换
    subprocess.run(
        ["git", "config", "core.autocrlf", "false"],
        cwd=root,
        check=True,
    )

    subprocess.run(
        ["git", "config", "user.name", "CodeFix Test"],
        cwd=root,
        check=True,
    )

    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=root,
        check=True,
    )

    (root / "sample.py").write_bytes(
        b"def calculate_average(total, count):\n"
        b"    return total / count\n"
    )

    for name, content in (extra_files or {}).items():
        (root / name).write_bytes(content)

    subprocess.run(
        ["git", "add", "-A"],
        cwd=root,
        check=True,
    )

    subprocess.run(
        ["git", "commit", "-m", "initial commit"],
        cwd=root,
        check=True,
        capture_output=True,
    )

    return root


# ==============================
# 1. 正常补丁测试
# ==============================

def test_validate_patch_success(tmp_path):
    """测试有效补丁能够通过 Git 检查。"""

    root = create_git_repo(tmp_path)

    source = root / "sample.py"
    original_content = source.read_bytes()

    result = validate_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.valid is True
    assert result.target_file == "sample.py"
    assert result.message == "Patch can be applied cleanly"

    # 检查验证过程没有修改源码
    assert source.read_bytes() == original_content


# ==============================
# 2. 路径安全测试
# ==============================

@pytest.mark.parametrize(
    "relative_path",
    [
        "../outside.py",
        "C:/outside.py",
        "C:outside.py",
        "/outside.py",
        r"..\outside.py",
    ],
)
def test_validate_patch_rejects_unsafe_path(
    tmp_path,
    relative_path,
):
    """测试拒绝不安全的文件路径。"""

    root = create_git_repo(tmp_path)

    result = validate_patch(
        root,
        relative_path,
        VALID_PATCH,
    )

    assert result.valid is False


def test_validate_patch_missing_file(tmp_path):
    """测试目标文件不存在。"""

    root = create_git_repo(tmp_path)

    result = validate_patch(
        root,
        "missing.py",
        VALID_PATCH,
    )

    assert result.valid is False
    assert result.message == "Target file does not exist"


# ==============================
# 3. 补丁内容测试
# ==============================

def test_validate_patch_empty(tmp_path):
    """测试空补丁。"""

    root = create_git_repo(tmp_path)

    result = validate_patch(
        root,
        "sample.py",
        "",
    )

    assert result.valid is False
    assert result.message == "Patch content cannot be empty"


def test_validate_patch_invalid_diff(tmp_path):
    """测试非法 Diff 格式。"""

    root = create_git_repo(tmp_path)

    result = validate_patch(
        root,
        "sample.py",
        "invalid patch",
    )

    assert result.valid is False


def test_validate_patch_wrong_file(tmp_path):
    """测试补丁修改了非目标文件。"""

    root = create_git_repo(
        tmp_path,
        {
            "other.py": b"print('hello')\n",
        },
    )

    result = validate_patch(
        root,
        "other.py",
        VALID_PATCH,
    )

    assert result.valid is False
    assert result.message == "Patch modifies an unexpected file"


def test_validate_patch_multiple_files(tmp_path):
    """测试拒绝同时修改多个文件的补丁。"""

    root = create_git_repo(
        tmp_path,
        {
            "other.py": b"print('old')\n",
        },
    )

    second_patch = """diff --git a/other.py b/other.py
index 3333333..4444444 100644
--- a/other.py
+++ b/other.py
@@ -1 +1,2 @@
 print('old')
+print('new')
"""

    combined_patch = VALID_PATCH + second_patch

    result = validate_patch(
        root,
        "sample.py",
        combined_patch,
    )

    assert result.valid is False
    assert result.message == "Patch must modify exactly one file"


# ==============================
# 4. 补丁应用检查
# ==============================

def test_validate_patch_context_mismatch(tmp_path):
    """测试源码上下文不匹配时拒绝补丁。"""

    root = create_git_repo(tmp_path)

    invalid_patch = VALID_PATCH.replace(
        "def calculate_average(total, count):",
        "def another_function(total, count):",
    )

    result = validate_patch(
        root,
        "sample.py",
        invalid_patch,
    )

    assert result.valid is False
    assert result.message == "Patch cannot be applied cleanly"


def test_validate_patch_non_git_directory(tmp_path):
    """测试非 Git 仓库不能进行补丁验证。"""

    root = tmp_path / "not_git"
    root.mkdir()

    (root / "sample.py").write_text(
        "print('hello')\n",
        encoding="utf-8",
    )

    result = validate_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.valid is False
    assert result.message == "Directory is not a Git repository"


# ==============================
# 5. 参数验证
# ==============================

def test_validate_patch_invalid_timeout(tmp_path):
    """测试非法超时时间。"""

    root = create_git_repo(tmp_path)

    with pytest.raises(ValueError):
        validate_patch(
            root,
            "sample.py",
            VALID_PATCH,
            timeout_seconds=0,
        )


def test_validate_patch_rejects_symlink_outside_repository(
    tmp_path,
):
    """测试拒绝指向仓库外部的符号链接。"""

    root = create_git_repo(tmp_path)

    outside_file = tmp_path / "outside.py"
    outside_file.write_text(
        "print('outside')\n",
        encoding="utf-8",
    )

    symlink_file = root / "linked.py"

    try:
        symlink_file.symlink_to(outside_file)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(
            f"Symbolic links unavailable: {exc}"
        )

    result = validate_patch(
        root,
        "linked.py",
        VALID_PATCH,
    )

    assert result.valid is False
    assert result.message == (
        "Target file is outside the repository"
    )

def test_validate_reverse_patch_success(tmp_path):
    """测试已经应用的补丁能够通过反向验证。"""

    root = create_git_repo(tmp_path)

    # 先真正应用补丁
    subprocess.run(
        ["git", "apply"],
        cwd=root,
        input=VALID_PATCH.encode("utf-8"),
        check=True,
        capture_output=True,
    )

    source = root / "sample.py"
    original_content = source.read_bytes()

    # 验证是否可以安全撤销
    result = validate_reverse_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.valid is True
    assert result.target_file == "sample.py"
    assert result.message == "Patch can be reversed cleanly"

    # 验证检查过程没有修改源码
    assert source.read_bytes() == original_content

def test_validate_reverse_patch_rejects_unapplied_patch(
    tmp_path,
):
    """测试尚未应用的补丁不能进行反向撤销。"""

    root = create_git_repo(tmp_path)

    result = validate_reverse_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.valid is False

    assert result.message == (
        "Patch cannot be reversed cleanly"
    )


BOM_CRLF_PATCH = (
    "diff --git a/sample.py b/sample.py\n"
    "index 09c5ea7..84b81dc 100644\n"
    "--- a/sample.py\n"
    "+++ b/sample.py\n"
    "@@ -1,2 +1,2 @@\n"
    " \ufeffdef add(a, b):\n"
    "-    return a * b\n"
    "+    return a + b\n"
)


def test_validate_patch_supports_bom_crlf_without_final_newline(
    tmp_path,
):
    """测试 BOM、CRLF、无末尾换行符的文件能够通过补丁验证。"""

    original_content = (
        b"\xef\xbb\xbfdef add(a, b):\r\n"
        b"    return a * b"
    )

    root = create_git_repo(
        tmp_path,
        {
            "sample.py": original_content,
        },
    )

    source = root / "sample.py"

    result = validate_patch(
        root,
        "sample.py",
        BOM_CRLF_PATCH,
    )

    assert result.valid is True
    assert result.target_file == "sample.py"

    # 验证过程不能修改原始文件
    assert source.read_bytes() == original_content
