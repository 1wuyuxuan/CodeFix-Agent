
from pathlib import Path

from app.schemas.diagnosis import RepositoryDiagnosis


def _normalize_code_line(line: str) -> str:
    """规范化代码行，减少空格差异带来的影响。"""

    return " ".join(line.strip().split())


def _resolve_repository_file(
    root: Path,
    relative_path: str,
) -> Path | None:
    """解析文件路径，并检查是否位于仓库内部。"""

    relative = Path(relative_path)

    # 不允许直接使用绝对路径
    if relative.is_absolute() or relative.drive:
        return None

    file_path = (root / relative).resolve()

    try:
        file_path.relative_to(root)
    except ValueError:
        return None

    return file_path


def _match_evidence(
    lines: list[str],
    evidence: str,
    line: int,
    radius: int = 10,
) -> bool:
    """检查代码证据是否出现在报告行号附近。"""

    if not evidence or not evidence.strip():
        return False

    evidence_lines = [
        _normalize_code_line(item)
        for item in evidence.splitlines()
        if item.strip()
    ]

    if not evidence_lines:
        return False

    # 只检查报告行号附近的代码
    start = max(0, line - 1 - radius)
    end = min(len(lines), line + radius)

    source_lines = [
        _normalize_code_line(item)
        for item in lines[start:end]
    ]

    # 单行证据允许匹配源码中的部分内容
    if len(evidence_lines) == 1:
        return any(
            evidence_lines[0] in source_line
            for source_line in source_lines
        )

    # 多行证据要求连续匹配
    for index in range(
        len(source_lines) - len(evidence_lines) + 1
    ):
        if (
            source_lines[index:index + len(evidence_lines)]
            == evidence_lines
        ):
            return True

    return False


def validate_diagnosis(
    diagnosis: RepositoryDiagnosis,
    repository_path: str | Path,
    changed_line_map: dict[str, set[int] | list[int]] | None = None,
) -> RepositoryDiagnosis:
    """对仓库诊断结果进行静态验证。"""

    root = Path(repository_path).expanduser().resolve()

    if not root.is_dir():
        raise NotADirectoryError(
            f"Repository directory does not exist: {root}"
        )

    validated_findings = []

    for finding in diagnosis.findings:

        messages = []
        status = "needs_review"

        # 1. 检查文件路径
        file_path = _resolve_repository_file(
            root,
            finding.file,
        )

        if file_path is None:
            messages.append(
                "文件路径无效或超出仓库根目录。"
            )

            status = "rejected"

        elif not file_path.is_file():
            messages.append(
                "目标文件不存在，可能已经被删除或移动。"
            )

        else:
            messages.append(
                "文件存在，路径检查通过。"
            )

            # 2. 读取文件内容
            try:
                lines = file_path.read_text(
                    encoding="utf-8-sig",
                    errors="replace",
                ).splitlines()

            except OSError as exc:
                lines = None
                messages.append(
                    f"文件读取失败：{exc}"
                )

            if lines is not None:

                # 3. 检查行号
                if finding.line is None:
                    messages.append(
                        "未提供有效的 Bug 行号。"
                    )

                elif finding.line > len(lines):
                    messages.append(
                        f"报告行号超出文件范围，"
                        f"文件共 {len(lines)} 行。"
                    )

                else:
                    messages.append(
                        f"行号有效：第 {finding.line} 行。"
                    )

                    # 4. 检查代码证据
                    if _match_evidence(
                        lines,
                        finding.evidence,
                        finding.line,
                    ):
                        messages.append(
                            "代码证据在报告行号附近匹配成功。"
                        )
                    else:
                        messages.append(
                            "未能在报告行号附近找到对应代码证据。"
                        )

                # 5. 检查是否属于本次代码变更
                if changed_line_map is None:
                    messages.append(
                        "未提供 Git 变更行号，"
                        "暂时无法判断问题是否由本次修改引入。"
                    )

                else:
                    relative_key = Path(
                        finding.file.replace("\\", "/")
                    ).as_posix()

                    changed_lines = changed_line_map.get(
                        relative_key
                    )

                    if changed_lines is None:
                        messages.append(
                            "该文件不在已提供的变更行号清单中。"
                        )

                    elif finding.line in changed_lines:
                        messages.append(
                            "报告行号属于本次新增或修改的代码行。"
                        )

                    else:
                        messages.append(
                            "报告行号不属于本次新增或修改的代码行，"
                            "需要进一步检查关联代码。"
                        )

        # 静态检查不能直接证明 Bug 成立
        if status != "rejected":
            status = "needs_review"

        validated_findings.append(
            finding.model_copy(
                update={
                    "validation_status": status,
                    "validation_messages": messages,
                }
            )
        )

    return diagnosis.model_copy(
        update={
            "findings": validated_findings,
        }
    )
