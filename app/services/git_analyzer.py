
import difflib
import subprocess
from pathlib import Path


def _run_git(
    cwd: Path,
    *args: str,
    check: bool = True,
) -> subprocess.CompletedProcess:
    """执行 Git 命令。"""

    try:
        result = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Git executable not found") from exc

    if check and result.returncode != 0:
        raise RuntimeError(
            f"Git command failed: git {' '.join(args)}\n"
            f"{result.stderr.strip()}"
        )

    return result


def _get_repo_root(repository_path: str | Path) -> Path:
    """获取 Git 仓库根目录。"""

    path = Path(repository_path).expanduser().resolve()

    if not path.exists():
        raise FileNotFoundError(
            f"Repository path does not exist: {path}"
        )

    if not path.is_dir():
        raise NotADirectoryError(
            f"Repository path is not a directory: {path}"
        )

    result = _run_git(
        path,
        "rev-parse",
        "--show-toplevel",
        check=False,
    )

    if result.returncode != 0:
        raise ValueError(
            f"Not a Git repository: {path}"
        )

    return Path(result.stdout.strip()).resolve()


def get_repository_info(
    repository_path: str | Path,
) -> dict:
    """获取仓库分支和提交信息。"""

    root = _get_repo_root(repository_path)

    branch = _run_git(
        root,
        "branch",
        "--show-current",
    ).stdout.strip()

    commit = _run_git(
        root,
        "rev-parse",
        "HEAD",
    ).stdout.strip()

    return {
        "root_path": str(root),
        "branch": branch or None,
        "current_commit": commit,
    }


def get_working_tree_status(
    repository_path: str | Path,
) -> dict:
    """获取 Git 工作区状态。"""

    root = _get_repo_root(repository_path)

    output = _run_git(
        root,
        "status",
        "--short",
        "--untracked-files=all",
    ).stdout

    entries = [
        line for line in output.splitlines()
        if line.strip()
    ]

    return {
        "is_dirty": bool(entries),
        "changed_file_count": len(entries),
        "entries": entries,
    }


def get_changed_files(
    repository_path: str | Path,
) -> list[dict]:
    """获取新增、修改、删除和未跟踪文件。"""

    root = _get_repo_root(repository_path)

    changed_files = []

    # 获取相对于 HEAD 的已跟踪文件变化
    result = _run_git(
        root,
        "diff",
        "HEAD",
        "--no-renames",
        "--name-status",
        "-z",
    )

    tokens = result.stdout.split("\0")

    for index in range(0, len(tokens) - 1, 2):
        file_status = tokens[index]
        file_path = tokens[index + 1]

        if file_status and file_path:
            changed_files.append({
                "status": file_status,
                "path": file_path,
            })

    # 获取尚未纳入 Git 跟踪的文件
    result = _run_git(
        root,
        "ls-files",
        "--others",
        "--exclude-standard",
        "-z",
    )

    untracked_files = [
        path for path in result.stdout.split("\0")
        if path
    ]

    for file_path in untracked_files:
        changed_files.append({
            "status": "??",
            "path": file_path,
        })

    changed_files.sort(
        key=lambda item: item["path"]
    )

    return changed_files


def get_file_diff(
    repository_path: str | Path,
    relative_path: str,
) -> str:
    """获取指定文件的具体代码差异。"""

    root = _get_repo_root(repository_path)

    # 检查文件路径，防止访问仓库外部文件
    candidate = (
        root / relative_path
    ).resolve()

    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "File path is outside the repository"
        ) from exc

    git_path = Path(relative_path).as_posix()

    # 获取已跟踪文件的 Git Diff
    result = _run_git(
        root,
        "diff",
        "HEAD",
        "--no-ext-diff",
        "--unified=3",
        "--",
        git_path,
    )

    if result.stdout:
        return result.stdout

    # 判断文件是否已经被 Git 跟踪
    tracked_result = _run_git(
        root,
        "ls-files",
        "--error-unmatch",
        "--",
        git_path,
        check=False,
    )

    if tracked_result.returncode == 0:
        return ""

    # 未跟踪文件通过统一差异格式生成 Diff
    if not candidate.is_file():
        raise FileNotFoundError(
            f"File does not exist: {relative_path}"
        )

    content = candidate.read_text(
        encoding="utf-8",
        errors="replace",
    )

    diff = difflib.unified_diff(
        [],
        content.splitlines(keepends=True),
        fromfile="/dev/null",
        tofile=f"b/{git_path}",
        n=3,
    )

    return "".join(diff)


def analyze_diff(
    repository_path: str | Path,
) -> dict:
    """汇总 Git 仓库变更分析结果。"""

    repository_info = get_repository_info(
        repository_path
    )

    working_tree = get_working_tree_status(
        repository_path
    )

    changed_files = get_changed_files(
        repository_path
    )

    summary = {
        "total_changed_file_count": len(changed_files),
        "added_file_count": sum(
            item["status"] == "A"
            for item in changed_files
        ),
        "modified_file_count": sum(
            item["status"] == "M"
            for item in changed_files
        ),
        "deleted_file_count": sum(
            item["status"] == "D"
            for item in changed_files
        ),
        "untracked_file_count": sum(
            item["status"] == "??"
            for item in changed_files
        ),
    }

    return {
        "repository": repository_info,
        "working_tree": working_tree,
        "summary": summary,
        "changed_files": changed_files,
    }
