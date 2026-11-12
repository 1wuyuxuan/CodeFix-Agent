
import re
import subprocess
from pathlib import Path

from app.services.git_analyzer import (
    get_changed_files,
    get_file_diff,
    get_repository_info,
)
from app.services.parser import parse_python_code


HUNK_PATTERN = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@"
)


def parse_diff_hunks(diff: str) -> dict:
    """提取 Git Diff 中新增和删除的代码行号。"""

    old_line = None
    new_line = None

    old_changed_lines = set()
    new_changed_lines = set()

    for line in diff.splitlines():

        match = HUNK_PATTERN.match(line)

        if match:
            old_line = int(match.group(1))
            new_line = int(match.group(3))
            continue

        if old_line is None or new_line is None:
            continue

        if line.startswith("\\"):
            continue

        if line.startswith(" "):
            old_line += 1
            new_line += 1

        elif line.startswith("-"):
            old_changed_lines.add(old_line)
            old_line += 1

        elif line.startswith("+"):
            new_changed_lines.add(new_line)
            new_line += 1

    return {
        "old_changed_lines": sorted(old_changed_lines),
        "new_changed_lines": sorted(new_changed_lines),
    }


def _read_head_file(
    repository_root: Path,
    relative_path: str,
) -> str | None:
    """读取 HEAD 提交中的文件内容。"""

    result = subprocess.run(
        ["git", "show", f"HEAD:{relative_path}"],
        cwd=str(repository_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    if result.returncode != 0:
        return None

    return result.stdout


def _find_affected_symbols(
    symbols: list[dict],
    changed_lines: list[int],
) -> list[dict]:
    """根据变化行号定位相关函数和类。"""

    affected = []

    for symbol in symbols:

        start = symbol.get("lineno", 0)
        end = symbol.get("end_lineno", start)

        matched_lines = [
            line for line in changed_lines
            if start <= line <= end
        ]

        if matched_lines:
            item = dict(symbol)
            item["changed_lines"] = matched_lines
            affected.append(item)

    return affected


def _find_module_scope_lines(
    symbols: list[dict],
    changed_lines: list[int],
) -> list[int]:
    """识别不属于任何函数或类的变化行。"""

    covered_lines = set()

    for symbol in symbols:
        start = symbol.get("lineno", 0)
        end = symbol.get("end_lineno", start)

        covered_lines.update(
            range(start, end + 1)
        )

    return [
        line for line in changed_lines
        if line not in covered_lines
    ]


def analyze_file_change(
    repository_path: str | Path,
    file_info: dict,
) -> dict:
    """分析单个文件的代码变化及其涉及的函数和类。"""

    repository_info = get_repository_info(
        repository_path
    )

    root = Path(repository_info["root_path"])

    relative_path = file_info["path"]
    file_status = file_info["status"]

    suffix = Path(relative_path).suffix.lower()

    if suffix not in {".py", ".pyi"}:
        return {
            "path": relative_path,
            "status": file_status,
            "analysis_status": "unsupported_language",
        }

    # 获取 Git Diff
    diff = get_file_diff(
        root,
        relative_path,
    )

    line_changes = parse_diff_hunks(diff)

    old_changed_lines = line_changes["old_changed_lines"]
    new_changed_lines = line_changes["new_changed_lines"]

    # 获取当前文件内容
    current_path = (root / relative_path).resolve()

    new_content = None

    if current_path.is_file():
        new_content = current_path.read_text(
            encoding="utf-8-sig",
            errors="replace",
        )

    # 获取 HEAD 中的旧文件内容
    old_content = None

    if file_status != "??":
        old_content = _read_head_file(
            root,
            relative_path,
        )

    # 解析旧版本
    old_parse = (
        parse_python_code(old_content)
        if old_content is not None
        else None
    )

    # 解析当前版本
    new_parse = (
        parse_python_code(new_content)
        if new_content is not None
        else None
    )

    old_symbols = (
        old_parse["symbols"]
        if old_parse is not None
        else []
    )

    new_symbols = (
        new_parse["symbols"]
        if new_parse is not None
        else []
    )

    # 定位变化涉及的函数和类
    old_affected = _find_affected_symbols(
        old_symbols,
        old_changed_lines,
    )

    new_affected = _find_affected_symbols(
        new_symbols,
        new_changed_lines,
    )

    return {
        "path": relative_path,
        "status": file_status,
        "analysis_status": "ok",

        "old_changed_lines": old_changed_lines,
        "new_changed_lines": new_changed_lines,

        "old_affected_symbols": old_affected,
        "new_affected_symbols": new_affected,

        "old_module_scope_lines": _find_module_scope_lines(
            old_symbols,
            old_changed_lines,
        ),

        "new_module_scope_lines": _find_module_scope_lines(
            new_symbols,
            new_changed_lines,
        ),

        "parse_errors": {
            "old": (
                old_parse["parse_error"]
                if old_parse else None
            ),
            "new": (
                new_parse["parse_error"]
                if new_parse else None
            ),
        },
    }


def analyze_repository_changes(
    repository_path: str | Path,
) -> dict:
    """分析仓库所有变化文件的 AST 影响范围。"""

    repository_info = get_repository_info(
        repository_path
    )

    changed_files = get_changed_files(
        repository_path
    )

    results = []

    for file_info in changed_files:
        result = analyze_file_change(
            repository_path,
            file_info,
        )
        results.append(result)

    python_results = [
        item for item in results
        if item["analysis_status"] == "ok"
    ]

    return {
        "repository": repository_info,

        "summary": {
            "total_changed_file_count": len(results),
            "python_file_count": len(python_results),
            "unsupported_file_count": (
                len(results) - len(python_results)
            ),
            "affected_symbol_count": sum(
                len(item["new_affected_symbols"])
                + len(item["old_affected_symbols"])
                for item in python_results
            ),
            "parse_error_file_count": sum(
                item["parse_errors"]["old"] is not None
                or item["parse_errors"]["new"] is not None
                for item in python_results
            ),
        },

        "files": results,
    }
