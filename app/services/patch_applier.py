
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
import shlex
import subprocess

from app.services.patch_validator import (
    validate_patch,
    validate_reverse_patch,
)



@dataclass(frozen=True)
class PatchApplyResult:
    """代码补丁应用结果。"""

    applied: bool
    target_file: str
    message: str
    stdout: str = ""
    stderr: str | None = None
    outcome_unknown: bool = False



def _normalize_relative_path(relative_path: str) -> str:
    """规范化相对路径，并拒绝不安全路径。"""

    if not isinstance(relative_path, str) or not relative_path.strip():
        raise ValueError("Target file path cannot be empty")

    if "\x00" in relative_path:
        raise ValueError("Invalid file path")

    windows_path = PureWindowsPath(relative_path)

    if (
        windows_path.is_absolute()
        or windows_path.drive
        or windows_path.root
    ):
        raise ValueError("Absolute paths are not allowed")

    normalized = relative_path.replace("\\", "/")

    parts = normalized.split("/")

    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("Invalid relative file path")

    return PurePosixPath(normalized).as_posix()


def _validate_patch_headers(
    patch_diff: str,
    relative_path: str,
) -> None:
    """检查补丁文件头，确保只修改指定文件。"""

    if not isinstance(patch_diff, str) or not patch_diff.strip():
        raise ValueError("Patch content cannot be empty")

    lines = patch_diff.splitlines()

    # 1. 检查 Git Diff 文件头
    diff_headers = [
        line for line in lines
        if line.startswith("diff --git ")
    ]

    if len(diff_headers) != 1:
        raise ValueError(
            "Patch must modify exactly one file"
        )

    try:
        diff_parts = shlex.split(diff_headers[0])

    except ValueError as exc:
        raise ValueError(
            "Invalid Git diff header"
        ) from exc

    if len(diff_parts) != 4:
        raise ValueError("Invalid Git diff header")

    expected_old = f"a/{relative_path}"
    expected_new = f"b/{relative_path}"

    if (
        diff_parts[2] != expected_old
        or diff_parts[3] != expected_new
    ):
        raise ValueError(
            "Patch contains an unexpected file path"
        )

    # 2. 检查是否包含有效修改区块
    hunk_index = next(
        (
            index
            for index, line in enumerate(lines)
            if line.startswith("@@ ")
        ),
        None,
    )

    if hunk_index is None:
        raise ValueError("Patch does not contain a valid hunk")

    header_lines = lines[:hunk_index]

    old_headers = [
        line for line in header_lines
        if line.startswith("--- ")
    ]

    new_headers = [
        line for line in header_lines
        if line.startswith("+++ ")
    ]

    if len(old_headers) != 1 or len(new_headers) != 1:
        raise ValueError("Invalid Unified Diff file headers")

    try:
        old_path = shlex.split(old_headers[0][4:])[0]
        new_path = shlex.split(new_headers[0][4:])[0]

    except (ValueError, IndexError) as exc:
        raise ValueError(
            "Invalid Unified Diff file path"
        ) from exc

    # 不允许删除文件、创建其他文件或重命名文件
    if (
        old_path != expected_old
        or new_path != expected_new
    ):
        raise ValueError(
            "Unified Diff paths do not match target file"
        )


def apply_patch(
    repository_path: str | Path,
    relative_path: str,
    patch_diff: str,
    timeout_seconds: float = 10.0,
) -> PatchApplyResult:
    """
    将经过验证的代码补丁应用到仓库。

    1. 检查仓库和目标文件路径。
    2. 检查补丁文件头。
    3. 调用 Patch Validator 验证补丁。
    4. 使用 Git Apply 应用补丁。
    5. 检查应用结果。

    不会主动覆盖其他文件的已有修改。
    """

    if timeout_seconds <= 0:
        raise ValueError(
            "timeout_seconds must be greater than 0"
        )

    root = Path(
        repository_path
    ).expanduser().resolve()

    if not root.is_dir():
        return PatchApplyResult(
            applied=False,
            target_file=str(relative_path),
            message="Repository directory does not exist",
        )

    # 1. 检查目标文件路径
    try:
        normalized_path = _normalize_relative_path(
            relative_path
        )

    except ValueError as exc:
        return PatchApplyResult(
            applied=False,
            target_file=str(relative_path),
            message=str(exc),
        )

    target_file = (
        root / Path(*PurePosixPath(normalized_path).parts)
    ).resolve()

    try:
        target_file.relative_to(root)

    except ValueError:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Target file is outside the repository",
        )

    if not target_file.is_file():
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Target file does not exist",
        )

    # 2. 检查补丁文件头
    try:
        _validate_patch_headers(
            patch_diff,
            normalized_path,
        )

    except ValueError as exc:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message=str(exc),
        )

    # 3. 调用已有补丁验证模块
    validation = validate_patch(
        repository_path=root,
        relative_path=normalized_path,
        patch_diff=patch_diff,
        timeout_seconds=timeout_seconds,
    )

    if not validation.valid:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message=validation.message,
            stderr=validation.stderr,
        )

    # 4. 使用 Git Apply 正式应用补丁

    git_args = [
        "git",
        "apply",
        "--ignore-space-change",
    ]

    # 只有补丁包含无末尾换行符标记时才启用
    if "\\ No newline at end of file" in patch_diff:
        git_args.append("--inaccurate-eof")

    git_args.append("--whitespace=error")
    try:
        result = subprocess.run(
            git_args,
            cwd=root,
            input=patch_diff.encode("utf-8"),
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )

        # 将 Git 返回的字节数据转换成字符串
        stdout = result.stdout.decode(
            "utf-8",
            errors="replace",
        )

        stderr = result.stderr.decode(
            "utf-8",
            errors="replace",
        )



    except subprocess.TimeoutExpired:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Patch application timed out",
            outcome_unknown=True,
        )

    except FileNotFoundError:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Git executable not found",
        )

    # 5. 检查 Git 执行结果
    if result.returncode != 0:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Patch application failed",
            stdout=stdout.strip(),
            stderr=stderr.strip(),
        )

    # 6. 检查目标文件是否仍然存在
    if not target_file.is_file():
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Target file is missing after patch application",
        )

    return PatchApplyResult(
        applied=True,
        target_file=normalized_path,
        message="Patch applied successfully",
        stdout=stdout.strip(),
        stderr=stderr.strip() or None,
    )


def rollback_patch(
    repository_path: str | Path,
    relative_path: str,
    patch_diff: str,
    timeout_seconds: float = 10.0,
) -> PatchApplyResult:
    """
    安全撤销已经应用的代码补丁。

    1. 检查仓库和目标文件路径。
    2. 检查补丁文件头。
    3. 验证反向补丁能否安全应用。
    4. 使用 Git Reverse Apply 执行回滚。
    5. 检查回滚结果。

    如果用户已有修改与回滚内容冲突，
    则拒绝执行回滚。
    """

    if timeout_seconds <= 0:
        raise ValueError(
            "timeout_seconds must be greater than 0"
        )

    root = Path(
        repository_path
    ).expanduser().resolve()

    if not root.is_dir():
        return PatchApplyResult(
            applied=False,
            target_file=str(relative_path),
            message="Repository directory does not exist",
        )

    # 1. 检查目标文件路径
    try:
        normalized_path = _normalize_relative_path(
            relative_path
        )

    except ValueError as exc:
        return PatchApplyResult(
            applied=False,
            target_file=str(relative_path),
            message=str(exc),
        )

    target_file = (
        root / Path(*PurePosixPath(normalized_path).parts)
    ).resolve()

    try:
        target_file.relative_to(root)

    except ValueError:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Target file is outside the repository",
        )

    if not target_file.is_file():
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Target file does not exist",
        )

    # 2. 检查补丁文件头
    try:
        _validate_patch_headers(
            patch_diff,
            normalized_path,
        )

    except ValueError as exc:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message=str(exc),
        )

    # 3. 检查反向补丁是否可以安全应用
    validation = validate_reverse_patch(
        repository_path=root,
        relative_path=normalized_path,
        patch_diff=patch_diff,
        timeout_seconds=timeout_seconds,
    )

    if not validation.valid:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message=validation.message,
            stderr=validation.stderr,
        )

    # 4. 使用 Git Reverse Apply 执行回滚

    # 构建 Git 回滚命令
    git_args = [
        "git",
        "apply",
        "--reverse",
        "--ignore-space-change",
    ]

    # 只有补丁包含无末尾换行符标记时才启用
    if "\\ No newline at end of file" in patch_diff:
        git_args.append("--inaccurate-eof")

    git_args.append("--whitespace=error")

    try:
        result = subprocess.run(
            git_args,
            cwd=root,
            input=patch_diff.encode("utf-8"),
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )

        stdout = result.stdout.decode(
            "utf-8",
            errors="replace",
        )

        stderr = result.stderr.decode(
            "utf-8",
            errors="replace",
        )


    except subprocess.TimeoutExpired:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message=(
                "Patch rollback timed out. "
                "The rollback outcome is unknown. "
                "Manual inspection is required."
            ),
            outcome_unknown=True,
        )

    except FileNotFoundError:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Git executable not found",
        )

    # 5. 检查 Git 执行结果
    if result.returncode != 0:
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Patch rollback failed",
            stdout=stdout.strip(),
            stderr=stderr.strip(),
        )

    # 6. 检查目标文件是否仍然存在
    if not target_file.is_file():
        return PatchApplyResult(
            applied=False,
            target_file=normalized_path,
            message="Target file is missing after rollback",
        )

    return PatchApplyResult(
        applied=True,
        target_file=normalized_path,
        message="Patch rolled back successfully",
        stdout=stdout.strip(),
        stderr=stderr.strip() or None,
    )
