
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

    if line < 1 or line > len(lines):
        return False

    # 同时兼容真实换行符和模型输出的转义换行符
    evidence_candidates = [evidence]

    normalized_evidence = (
        evidence
        .replace("\\r\\n", "\n")
        .replace("\\n", "\n")
        .replace("\\r", "\n")
    )

    if normalized_evidence != evidence:
        evidence_candidates.append(
            normalized_evidence
        )

    # 获取报告行号对应的真实源码
    target_source_line = _normalize_code_line(
        lines[line - 1]
    )

    # 只检查报告行号附近的代码
    start = max(0, line - 1 - radius)
    end = min(len(lines), line + radius)

    source_lines = [
        _normalize_code_line(item)
        for item in lines[start:end]
    ]

    # 依次检查模型提供的证据
    for candidate in evidence_candidates:

        evidence_lines = [
            _normalize_code_line(item)
            for item in candidate.splitlines()
            if item.strip()
        ]

        if not evidence_lines:
            continue

        # 1. 优先检查报告行号对应的源码
        # 允许证据中同时包含解释文字和其他测试代码
        if target_source_line and any(
            target_source_line in evidence_line
            for evidence_line in evidence_lines
        ):
            return True

        # 2. 单行证据匹配
        if len(evidence_lines) == 1:

            if any(
                evidence_lines[0] in source_line
                for source_line in source_lines
            ):
                return True

            continue

        # 3. 多行源码证据连续匹配
        for index in range(
            len(source_lines) - len(evidence_lines) + 1
        ):
            if (
                source_lines[
                    index:index + len(evidence_lines)
                ]
                == evidence_lines
            ):
                return True

    return False




def validate_diagnosis(
    diagnosis: RepositoryDiagnosis,
    repository_path: str | Path,
    changed_line_map: dict[str, set[int] | list[int]] | None = None,
    require_changed_line: bool = True,
) -> RepositoryDiagnosis:
    """对仓库诊断结果进行静态验证，并判断自动修复资格。

    require_changed_line:
        True：仓库变更诊断，要求 Bug 行号属于本次 Git 修改范围。
        False：问题驱动诊断，不要求 Bug 行号属于本次 Git 修改范围。
    """

    root = Path(repository_path).expanduser().resolve()

    if not root.is_dir():
        raise NotADirectoryError(
            f"Repository directory does not exist: {root}"
        )

    validated_findings = []

    # 自动修复最低置信度
    min_repair_confidence = 0.8

    for finding in diagnosis.findings:

        messages = []
        status = "needs_review"

        # 各项准入条件
        file_valid = False
        python_file = False
        line_valid = False
        evidence_valid = False
        changed_line_valid = False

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
            file_valid = True
            python_file = file_path.suffix.lower() == ".py"

            messages.append(
                "文件存在，路径检查通过。"
            )

            if python_file:
                messages.append(
                    "目标文件为 Python 文件。"
                )
            else:
                messages.append(
                    "当前修复生成器仅支持 Python 文件。"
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
                    line_valid = True

                    messages.append(
                        f"行号有效：第 {finding.line} 行。"
                    )

                    # 4. 检查代码证据
                    evidence_valid = _match_evidence(
                        lines,
                        finding.evidence,
                        finding.line,
                    )

                    if evidence_valid:
                        messages.append(
                            "代码证据在报告行号附近匹配成功。"
                        )
                    else:
                        messages.append(
                            "未能在报告行号附近找到对应代码证据。"
                        )

                # 5. 检查是否属于本次代码变更
                if not require_changed_line:
                    # 问题驱动诊断不要求 Git 变更行号
                    changed_line_valid = True

                    messages.append(
                        "当前为问题驱动诊断模式，不要求 Bug 行号属于本次 Git 变更。"
                    )

                elif changed_line_map is None:
                    messages.append(
                        "未提供 Git 变更行号，"
                        "无法判断问题是否由本次修改引入。"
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
                            "该文件不在本次变更清单中。"
                        )

                    elif (
                        finding.line is not None
                        and finding.line in changed_lines
                    ):
                        changed_line_valid = True

                        messages.append(
                            "报告行号属于本次新增或修改的代码行。"
                        )

                    else:
                        messages.append(
                            "报告行号不属于本次新增或修改的代码行。"
                        )

        # 6. 检查模型置信度
        confidence_valid = (
            finding.confidence >= min_repair_confidence
        )

        if confidence_valid:
            messages.append(
                "模型置信度达到自动修复准入要求。"
            )
        else:
            messages.append(
                "模型置信度不足，需要人工复核。"
            )

        # 7. 综合判断自动修复资格
        repair_eligible = all([
            file_valid,
            python_file,
            line_valid,
            evidence_valid,
            changed_line_valid,
            confidence_valid,
        ])

        if repair_eligible:
            messages.append(
                "满足自动补丁生成的准入条件。"
            )
        else:
            messages.append(
                "当前诊断不满足自动修复准入条件。"
            )

        # 静态检查不能直接证明 Bug 一定成立
        # 因此仍保留 needs_review 状态
        validated_findings.append(
            finding.model_copy(
                update={
                    "validation_status": status,
                    "validation_messages": messages,
                    "repair_eligible": repair_eligible,
                }
            )
        )

    return diagnosis.model_copy(
        update={
            "findings": validated_findings,
        }
    )
