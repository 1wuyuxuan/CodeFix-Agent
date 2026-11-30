
import subprocess

import pytest

from app.services.patch_applier import (
    apply_patch,
    rollback_patch,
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

BOM_CRLF_PATCH = (
    "diff --git a/sample.py b/sample.py\n"
    "index 1111111..2222222 100644\n"
    "--- a/sample.py\n"
    "+++ b/sample.py\n"
    "@@ -1,2 +1,2 @@\n"
    " \ufeffdef add(a, b):\n"
    "-    return a * b\n"
    "\\ No newline at end of file\n"
    "+    return a + b\n"
    "\\ No newline at end of file\n"
)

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
        file_path = root / name
        file_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        file_path.write_bytes(content)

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
# 1. 正常补丁应用
# ==============================

def test_apply_patch_success(tmp_path):
    """测试有效补丁能够成功应用。"""

    root = create_git_repo(tmp_path)

    result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.applied is True
    assert result.target_file == "sample.py"
    assert result.message == "Patch applied successfully"

    content = (root / "sample.py").read_text(
        encoding="utf-8"
    )

    assert "if count == 0:" in content
    assert "raise ValueError" in content

    # 补丁只修改工作区，不自动提交或暂存
    staged = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=root,
        check=False,
    )

    unstaged = subprocess.run(
        ["git", "diff", "--quiet"],
        cwd=root,
        check=False,
    )

    assert staged.returncode == 0
    assert unstaged.returncode == 1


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
def test_apply_patch_rejects_unsafe_path(
    tmp_path,
    relative_path,
):
    """测试拒绝不安全的文件路径。"""

    root = create_git_repo(tmp_path)

    result = apply_patch(
        root,
        relative_path,
        VALID_PATCH,
    )

    assert result.applied is False


def test_apply_patch_missing_file(tmp_path):
    """测试目标文件不存在。"""

    root = create_git_repo(tmp_path)

    result = apply_patch(
        root,
        "missing.py",
        VALID_PATCH,
    )

    assert result.applied is False
    assert result.message == "Target file does not exist"



def test_apply_patch_rejects_symlink_outside_repository(
    tmp_path,
):
    """测试拒绝通过符号链接修改仓库外部文件。"""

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

    result = apply_patch(
        root,
        "linked.py",
        VALID_PATCH,
    )

    assert result.applied is False
    assert result.message == (
        "Target file is outside the repository"
    )


# ==============================
# 3. 补丁内容安全测试
# ==============================

def test_apply_patch_empty(tmp_path):
    """测试拒绝空补丁。"""

    root = create_git_repo(tmp_path)

    result = apply_patch(
        root,
        "sample.py",
        "",
    )

    assert result.applied is False
    assert result.message == "Patch content cannot be empty"


def test_apply_patch_wrong_file(tmp_path):
    """测试拒绝修改非目标文件的补丁。"""

    root = create_git_repo(
        tmp_path,
        {
            "other.py": b"print('hello')\n",
        },
    )

    result = apply_patch(
        root,
        "other.py",
        VALID_PATCH,
    )

    assert result.applied is False
    assert result.message == "Patch contains an unexpected file path"


def test_apply_patch_multiple_files(tmp_path):
    """测试拒绝同时修改多个文件。"""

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

    result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH + second_patch,
    )

    assert result.applied is False
    assert result.message == "Patch must modify exactly one file"


# ==============================
# 4. 补丁应用失败测试
# ==============================

def test_apply_patch_context_mismatch(tmp_path):
    """测试源码上下文不匹配时拒绝应用。"""

    root = create_git_repo(tmp_path)

    source = root / "sample.py"
    original_content = source.read_bytes()

    invalid_patch = VALID_PATCH.replace(
        "def calculate_average(total, count):",
        "def another_function(total, count):",
    )

    result = apply_patch(
        root,
        "sample.py",
        invalid_patch,
    )

    assert result.applied is False
    assert result.message == "Patch cannot be applied cleanly"

    # 失败后原始源码不能发生变化
    assert source.read_bytes() == original_content


def test_apply_patch_non_git_directory(tmp_path):
    """测试非 Git 仓库不能应用补丁。"""

    root = tmp_path / "not_git"
    root.mkdir()

    (root / "sample.py").write_text(
        "def calculate_average(total, count):\n"
        "    return total / count\n",
        encoding="utf-8",
    )

    result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.applied is False
    assert result.message == "Directory is not a Git repository"


def test_apply_patch_invalid_timeout(tmp_path):
    """测试非法超时时间。"""

    root = create_git_repo(tmp_path)

    with pytest.raises(ValueError):
        apply_patch(
            root,
            "sample.py",
            VALID_PATCH,
            timeout_seconds=0,
        )



def test_apply_patch_timeout_marks_outcome_unknown(
    tmp_path,
    monkeypatch,
):
    """测试补丁应用超时时明确标记应用结果未知。"""

    root = create_git_repo(tmp_path)

    original_run = subprocess.run

    def fake_run(args, *call_args, **kwargs):
        command = [str(item) for item in args]

        # 只模拟正式应用补丁阶段超时
        # 前面的 Git 仓库检查和补丁验证仍然真实执行
        if command == [
            "git",
            "apply",
            "--ignore-space-change",
            "--whitespace=error",
        ]:
            raise subprocess.TimeoutExpired(
                cmd=args,
                timeout=kwargs.get("timeout", 10),
            )

        return original_run(
            args,
            *call_args,
            **kwargs,
        )

    monkeypatch.setattr(
        subprocess,
        "run",
        fake_run,
    )

    result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.applied is False
    assert result.outcome_unknown is True
    assert "timed out" in result.message.lower()


# ==============================
# 5. 用户已有修改保护
# ==============================

def test_apply_patch_preserves_unrelated_file_changes(
    tmp_path,
):
    """测试应用补丁时保留其他文件的未提交修改。"""

    root = create_git_repo(
        tmp_path,
        {
            "notes.txt": b"original notes\n",
        },
    )

    notes = root / "notes.txt"

    # 模拟用户修改了其他文件，但尚未提交
    notes.write_text(
        "user's existing changes\n",
        encoding="utf-8",
    )

    result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.applied is True

    assert notes.read_text(
        encoding="utf-8"
    ) == "user's existing changes\n"

    assert "count == 0" in (
        root / "sample.py"
    ).read_text(encoding="utf-8")


def test_apply_patch_preserves_same_file_unrelated_changes(
    tmp_path,
):
    """测试保留目标文件中与补丁无关的已有修改。"""

    root = create_git_repo(tmp_path)

    source = root / "sample.py"

    with source.open("a", encoding="utf-8") as file:
        file.write("\n# User's existing comment\n")

    result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.applied is True

    content = source.read_text(encoding="utf-8")

    assert "count == 0" in content
    assert "# User's existing comment" in content


# ==============================
# 6. 重复应用测试
# ==============================

def test_apply_patch_rejects_repeated_application(
    tmp_path,
):
    """测试同一个补丁不能重复应用。"""

    root = create_git_repo(tmp_path)

    first_result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert first_result.applied is True

    source = root / "sample.py"
    applied_content = source.read_bytes()

    second_result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert second_result.applied is False

    # 第二次应用失败不能破坏第一次的结果
    assert source.read_bytes() == applied_content


# ==============================
# 7. 补丁安全回滚测试
# ==============================

def test_rollback_patch_success(tmp_path):
    """测试正常应用补丁后能够成功回滚。"""

    root = create_git_repo(tmp_path)

    source = root / "sample.py"
    original_content = source.read_bytes()

    # 先应用补丁
    apply_result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert apply_result.applied is True

    # 再执行回滚
    rollback_result = rollback_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert rollback_result.applied is True
    assert rollback_result.target_file == "sample.py"
    assert rollback_result.message == "Patch rolled back successfully"

    # 确认源码恢复到原始状态
    assert source.read_bytes() == original_content


def test_rollback_patch_rejects_unapplied_patch(
    tmp_path,
):
    """测试尚未应用的补丁不能被回滚。"""

    root = create_git_repo(tmp_path)

    source = root / "sample.py"
    original_content = source.read_bytes()

    result = rollback_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.applied is False

    assert result.message == (
        "Patch cannot be reversed cleanly"
    )

    # 确认源码没有变化
    assert source.read_bytes() == original_content


def test_rollback_patch_preserves_user_changes(
    tmp_path,
):
    """测试回滚时保留用户在其他位置添加的代码。"""

    root = create_git_repo(tmp_path)

    source = root / "sample.py"

    # 先应用 AI 补丁
    apply_result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert apply_result.applied is True

    # 模拟用户在文件末尾添加自己的代码
    with source.open("a", encoding="utf-8") as file:
        file.write("\n# User's existing comment\n")

    # 执行回滚
    result = rollback_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.applied is True

    content = source.read_text(encoding="utf-8")

    # AI 添加的代码应该被撤销
    assert "if count == 0:" not in content
    assert "raise ValueError" not in content

    # 用户自己的代码应该保留
    assert "# User's existing comment" in content

    # 原始代码应该恢复
    assert "return total / count" in content


def test_rollback_patch_rejects_conflicting_user_changes(
    tmp_path,
):
    """测试用户修改了补丁区域后拒绝强制回滚。"""

    root = create_git_repo(tmp_path)

    source = root / "sample.py"

    # 先应用 AI 补丁
    apply_result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert apply_result.applied is True

    # 模拟用户修改 AI 补丁涉及的代码
    content = source.read_text(encoding="utf-8")

    content = content.replace(
        "if count == 0:",
        "if count < 0:",
    )

    source.write_text(
        content,
        encoding="utf-8",
    )

    # 保存用户修改后的源码
    modified_content = source.read_bytes()

    # 尝试回滚
    result = rollback_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.applied is False

    assert result.message == (
        "Patch cannot be reversed cleanly"
    )

    # 回滚失败时必须保留用户修改
    assert source.read_bytes() == modified_content


def test_rollback_patch_timeout_marks_outcome_unknown(
    tmp_path,
    monkeypatch,
):
    """测试回滚超时时明确标记回滚结果未知。"""

    root = create_git_repo(tmp_path)

    # 先真实应用补丁
    apply_result = apply_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert apply_result.applied is True

    original_run = subprocess.run

    def fake_run(args, *call_args, **kwargs):
        command = [str(item) for item in args]

        # 只模拟正式执行反向补丁时发生超时
        # 前面的 Git 检查和反向补丁验证仍然真实执行
        if command == [
            "git",
            "apply",
            "--reverse",
            "--ignore-space-change",
            "--whitespace=error",
        ]:
            raise subprocess.TimeoutExpired(
                cmd=args,
                timeout=kwargs.get("timeout", 10),
            )

        return original_run(
            args,
            *call_args,
            **kwargs,
        )

    monkeypatch.setattr(
        subprocess,
        "run",
        fake_run,
    )

    # 执行回滚
    result = rollback_patch(
        root,
        "sample.py",
        VALID_PATCH,
    )

    assert result.applied is False
    assert result.outcome_unknown is True
    assert "timed out" in result.message.lower()
    assert "outcome is unknown" in result.message.lower()

def test_apply_patch_supports_bom_crlf_without_final_newline(
    tmp_path,
):
    """测试应用补丁时保留 BOM、CRLF 和无末尾换行符。"""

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

    result = apply_patch(
        root,
        "sample.py",
        BOM_CRLF_PATCH,
    )

    assert result.applied is True

    updated_content = source.read_bytes()

    assert updated_content == (
        b"\xef\xbb\xbfdef add(a, b):\r\n"
        b"    return a + b"
    )

def test_rollback_patch_supports_bom_crlf_without_final_newline(
    tmp_path,
):
    """测试回滚后完整恢复原始文件格式。"""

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

    apply_result = apply_patch(
        root,
        "sample.py",
        BOM_CRLF_PATCH,
    )

    assert apply_result.applied is True

    rollback_result = rollback_patch(
        root,
        "sample.py",
        BOM_CRLF_PATCH,
    )

    assert rollback_result.applied is True
    assert source.read_bytes() == original_content
