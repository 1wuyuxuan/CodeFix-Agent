
import os
from hashlib import sha256
from pathlib import Path


# 支持识别的编程语言
LANGUAGE_BY_SUFFIX = {
    ".py": "python",
    ".pyi": "python",
    ".java": "java",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".c": "c",
    ".h": "c/c++",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".scala": "scala",
    ".sql": "sql",
    ".sh": "shell",
    ".vue": "vue",
}

# 扫描时需要跳过的目录
EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    "build",
    "dist",
    "target",
    ".next",
    ".nuxt",
    ".tox",
    "coverage",
}

# 默认只扫描不超过 1 MB 的文件
DEFAULT_MAX_FILE_SIZE = 1024 * 1024


def scan_repository(
    repository_path: str | Path,
    max_file_size: int = DEFAULT_MAX_FILE_SIZE,
) -> list[dict]:
    """扫描代码仓库，提取代码文件的基本信息。"""

    root = Path(repository_path).expanduser().resolve()

    # 检查仓库路径
    if not root.exists():
        raise FileNotFoundError(
            f"Repository path does not exist: {root}"
        )

    if not root.is_dir():
        raise NotADirectoryError(
            f"Repository path is not a directory: {root}"
        )

    if max_file_size <= 0:
        raise ValueError("max_file_size must be greater than 0")

    scanned_files = []

    # 遍历仓库目录
    for current_root, dirnames, filenames in os.walk(root):

        # 排除不需要扫描的目录
        dirnames[:] = [
            name for name in dirnames
            if name not in EXCLUDED_DIRS
        ]

        current_dir = Path(current_root)

        for filename in filenames:

            file_path = current_dir / filename

            # 跳过符号链接
            if file_path.is_symlink():
                continue

            # 根据文件后缀识别编程语言
            language = LANGUAGE_BY_SUFFIX.get(
                file_path.suffix.lower()
            )

            if language is None:
                continue

            try:
                # 获取文件大小
                file_size = file_path.stat().st_size

                # 跳过过大的文件
                if file_size > max_file_size:
                    continue

                # 读取文件内容
                content_bytes = file_path.read_bytes()

                # 使用 UTF-8 解码
                content = content_bytes.decode("utf-8-sig")

            except (OSError, UnicodeDecodeError):
                # 跳过无法读取或无法解码的文件
                continue

            # 获取相对于仓库根目录的路径
            relative_path = file_path.relative_to(
                root
            ).as_posix()

            # 计算 SHA-256 哈希值
            content_hash = sha256(
                content_bytes
            ).hexdigest()

            # 保存扫描结果
            scanned_files.append({
                "relative_path": relative_path,
                "language": language,
                "file_size": len(content_bytes),
                "content_hash": content_hash,
                "content": content,
                "symbols": [],
                "imports": [],
            })

    # 按相对路径排序
    scanned_files.sort(
        key=lambda item: item["relative_path"]
    )

    return scanned_files
