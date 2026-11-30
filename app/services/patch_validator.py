import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
import subprocess


@dataclass(frozen=True)
class PatchValidationResult:
    """代码补丁验证结果。"""

    valid: bool
    target_file: str
    message: str
    stderr: str | None = None

def _normalize_line_endings(content: bytes) -> bytes:
    """仅统一换行符，不改变代码内容。"""

    return (
        content
        .replace(b"\r\n", b"\n")
        .replace(b"\r", b"\n")
    )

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


def validate_patch(
    repository_path: str | Path,
    relative_path: str,
    patch_diff: str,
    timeout_seconds: float = 10.0,
    reverse: bool = False,
) -> PatchValidationResult:
    """
    验证代码补丁是否可以安全应用。

    1. 检查仓库路径。
    2. 检查目标文件路径。
    3. 检查补丁是否只修改目标文件。
    4. 检查 Unified Diff 格式。
    5. 使用 git apply --check 检查补丁能否应用。

    注意：本函数只进行检查，不会修改任何源码。
    """

    if timeout_seconds <= 0:
        raise ValueError(
            "timeout_seconds must be greater than 0"
        )

    root = Path(
        repository_path
    ).expanduser().resolve()

    if not root.is_dir():
        return PatchValidationResult(
            valid=False,
            target_file=str(relative_path),
            message="Repository directory does not exist",
        )

    # 1. 检查目标文件路径
    try:
        normalized_path = _normalize_relative_path(
            relative_path
        )

    except ValueError as exc:
        return PatchValidationResult(
            valid=False,
            target_file=str(relative_path),
            message=str(exc),
        )

    target_file = (
        root / Path(*PurePosixPath(normalized_path).parts)
    ).resolve()

    try:
        target_file.relative_to(root)

    except ValueError:
        return PatchValidationResult(
            valid=False,
            target_file=normalized_path,
            message="Target file is outside the repository",
        )

    if not target_file.is_file():
        return PatchValidationResult(
            valid=False,
            target_file=normalized_path,
            message="Target file does not exist",
        )

    # 2. 检查补丁内容
    if not isinstance(patch_diff, str) or not patch_diff.strip():
        return PatchValidationResult(
            valid=False,
            target_file=normalized_path,
            message="Patch content cannot be empty",
        )

    # 统一补丁本身的换行符
    normalized_patch = _normalize_line_endings(
        patch_diff.encode("utf-8")
    ).decode("utf-8")

    # 3. 执行 Git 检查

    # 3. 执行 Git 检查
    def run_git(
            args: list[str],
            input_text=None,
            cwd: Path | None = None,
    ):
        """执行 Git 命令，避免 Windows 文本模式转换补丁换行符。"""

        input_bytes = (
            input_text.encode("utf-8")
            if input_text is not None
            else None
        )

        result = subprocess.run(
            ["git", *args],
            cwd=cwd or root,
            input=input_bytes,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )

        return subprocess.CompletedProcess(
            args=result.args,
            returncode=result.returncode,
            stdout=result.stdout.decode(
                "utf-8",
                errors="replace",
            ),
            stderr=result.stderr.decode(
                "utf-8",
                errors="replace",
            ),
        )


    try:
        # 确认传入的是 Git 仓库根目录
        repo_result = run_git(
            ["rev-parse", "--show-toplevel"]
        )

        if repo_result.returncode != 0:
            return PatchValidationResult(
                valid=False,
                target_file=normalized_path,
                message="Directory is not a Git repository",
                stderr=repo_result.stderr.strip(),
            )

        git_root = Path(
            repo_result.stdout.strip()
        ).resolve()

        if git_root != root:
            return PatchValidationResult(
                valid=False,
                target_file=normalized_path,
                message="Repository path must be the Git root directory",
            )

        # 4. 解析补丁涉及的文件
        numstat_result = run_git(
            ["apply", "--numstat", "-z"],
            normalized_patch,
        )

        if numstat_result.returncode != 0:
            return PatchValidationResult(
                valid=False,
                target_file=normalized_path,
                message="Invalid Unified Diff format",
                stderr=numstat_result.stderr.strip(),
            )

        entries = [
            item
            for item in numstat_result.stdout.split("\0")
            if item
        ]

        if not entries:
            return PatchValidationResult(
                valid=False,
                target_file=normalized_path,
                message="Patch contains no file changes",
            )

        if len(entries) != 1:
            return PatchValidationResult(
                valid=False,
                target_file=normalized_path,
                message="Patch must modify exactly one file",
            )

        fields = entries[0].split("\t", 2)

        if len(fields) != 3:
            return PatchValidationResult(
                valid=False,
                target_file=normalized_path,
                message="Unable to parse patch file information",
            )

        changed_file = fields[2].replace("\\", "/")

        if changed_file != normalized_path:
            return PatchValidationResult(
                valid=False,
                target_file=normalized_path,
                message="Patch modifies an unexpected file",
            )

        # 5. 在临时目录中检查补丁
        check_args = ["apply"]

        if reverse:
            check_args.append("--reverse")

        check_args.extend([
            "--check",
            "--ignore-space-change",
            "--inaccurate-eof",
            "--whitespace=error",
        ])

        with tempfile.TemporaryDirectory(
                prefix="codefix-patch-check-"
        ) as temp_dir:

            temp_root = Path(temp_dir)

            # 在临时目录中重建目标文件路径
            temp_target = (
                    temp_root
                    / Path(*PurePosixPath(normalized_path).parts)
            )

            temp_target.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            try:
                original_bytes = target_file.read_bytes()

            except OSError as exc:
                return PatchValidationResult(
                    valid=False,
                    target_file=normalized_path,
                    message="Unable to read target file",
                    stderr=str(exc),
                )

            # 只统一临时文件的换行符
            temp_target.write_bytes(
                _normalize_line_endings(original_bytes)
            )

            # 在临时环境中检查补丁
            check_result = run_git(
                check_args,
                normalized_patch,
                cwd=temp_root,
            )

            if check_result.returncode != 0:
                message = (
                    "Patch cannot be reversed cleanly"
                    if reverse
                    else "Patch cannot be applied cleanly"
                )

                return PatchValidationResult(
                    valid=False,
                    target_file=normalized_path,
                    message=message,
                    stderr=check_result.stderr.strip(),
                )

        # 6. 验证通过
        message = (
            "Patch can be reversed cleanly"
            if reverse
            else "Patch can be applied cleanly"
        )

        return PatchValidationResult(
            valid=True,
            target_file=normalized_path,
            message=message,
        )


    except subprocess.TimeoutExpired:
        return PatchValidationResult(
            valid=False,
            target_file=normalized_path,
            message="Git patch validation timed out",
        )

    except FileNotFoundError:
        return PatchValidationResult(
            valid=False,
            target_file=normalized_path,
            message="Git executable not found",
        )


def validate_reverse_patch(
    repository_path: str | Path,
    relative_path: str,
    patch_diff: str,
    timeout_seconds: float = 10.0,
) -> PatchValidationResult:
    """
    检查已经应用的补丁能否安全撤销。

    1. 检查仓库和目标文件路径。
    2. 检查补丁涉及的文件。
    3. 使用 git apply --reverse --check
       检查反向补丁能否应用。
    4. 不修改任何源码。
    """

    return validate_patch(
        repository_path=repository_path,
        relative_path=relative_path,
        patch_diff=patch_diff,
        timeout_seconds=timeout_seconds,
        reverse=True,
    )
