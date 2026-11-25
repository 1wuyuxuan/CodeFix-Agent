
import logging
from typing import Any

from sqlalchemy.orm import Session

from app.crud.repository import get_repository

from app.models.repair_task import RepairTask
from app.models.repair_record import RepairRecord

from app.services.git_analyzer import (
    get_repository_info,
)

from app.services.problem_context_service import (
    retrieve_problem_context_with_understanding,
)

from app.services.diagnosis import (
    diagnose_repository,
)

from app.services.repair_generator import (
    generate_patch,
)

from app.services.patch_validator import (
    validate_patch,
)

from app.services.repair_service import (
    finish_repair_attempt,
    submit_patch_for_review,
)

from app.services.indexer import (
    index_repository,
)

logger = logging.getLogger(__name__)


# ============================
# 1. 选择符合条件的 Bug
# ============================

def select_repair_finding(
    findings: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """
    从诊断结果中选择最适合自动修复的 Bug。

    优先级：
    1. 必须满足 repair_eligible。
    2. 优先处理严重程度较高的问题。
    3. 严重程度相同时，优先选择置信度较高的问题。
    """

    severity_order = {
        "critical": 0,
        "high": 1,
        "medium": 2,
        "low": 3,
        "info": 4,
    }

    eligible = [
        item
        for item in findings
        if isinstance(item, dict)
        and item.get("repair_eligible") is True
    ]

    if not eligible:
        return None

    eligible.sort(
        key=lambda item: (
            severity_order.get(
                item.get("severity"),
                99,
            ),
            -float(item.get("confidence", 0)),
        )
    )

    return eligible[0]


# ============================
# 2. 整理诊断信息
# ============================

def format_finding_diagnosis(
    finding: dict[str, Any],
) -> str:
    """将结构化 Bug 诊断结果整理成可读文本。"""

    messages = finding.get(
        "validation_messages",
        [],
    )

    return "\n".join([
        f"Bug 标题：{finding.get('title', '')}",
        f"严重程度：{finding.get('severity', '')}",
        f"Bug 类型：{finding.get('bug_type', '')}",
        f"目标文件：{finding.get('file', '')}",
        f"问题行号：{finding.get('line', '')}",
        f"问题描述：{finding.get('description', '')}",
        f"代码证据：{finding.get('evidence', '')}",
        f"错误原因：{finding.get('root_cause', '')}",
        f"建议修复：{finding.get('suggested_fix', '')}",
        f"诊断置信度：{finding.get('confidence', 0)}",
        "静态验证结果：\n" + "\n".join(messages),
    ])



def format_diagnosis_overview(
    diagnosis: dict[str, Any],
) -> str:
    """整理没有符合自动修复条件时的诊断结果。"""

    lines = [
        f"整体评估：{diagnosis.get('overall_assessment', '')}",
        f"诊断总结：{diagnosis.get('summary', '')}",
    ]

    for index, finding in enumerate(
        diagnosis.get("findings", []),
        start=1,
    ):
        lines.append(
            f"\n问题 {index}：{finding.get('title', '')}"
        )

        lines.append(
            f"目标文件：{finding.get('file', '')}"
        )

        lines.append(
            f"问题行号：{finding.get('line', '')}"
        )

        lines.append(
            f"问题描述：{finding.get('description', '')}"
        )

        lines.append(
            f"代码证据：{finding.get('evidence', '')}"
        )

        lines.append(
            f"诊断置信度：{finding.get('confidence', 0)}"
        )

        lines.append(
            f"验证状态：{finding.get('validation_status', '')}"
        )

        lines.append(
            f"自动修复资格：{finding.get('repair_eligible', False)}"
        )

        messages = finding.get(
            "validation_messages",
            [],
        )

        lines.append("静态验证详细信息：")

        for message in messages:
            lines.append(f"- {message}")

    return "\n".join(lines)



# ============================
# 3. 失败处理
# ============================

def _finish_failed_attempt(
    db: Session,
    task: RepairTask,
    record: RepairRecord,
    diagnosis: str,
    error_message: str,
    root_cause: str | None = None,
    patch_diff: str | None = None,
) -> tuple[RepairTask, RepairRecord]:
    """统一保存自动修复失败结果。"""

    db.rollback()

    return finish_repair_attempt(
        db=db,
        repair_task_id=task.id,
        repair_record_id=record.id,
        diagnosis=diagnosis or "自动修复流程未能完成。",
        root_cause=root_cause,
        patch_diff=patch_diff,
        test_command=None,
        test_output=None,
        test_status="not_run",
        task_status="failed",
        error_message=error_message,
        rollback_status="not_attempted",
    )


# ============================
# 4. 自动修复主工作流
# ============================


def run_repair_workflow(
    db: Session,
    task: RepairTask,
    record: RepairRecord,
) -> tuple[RepairTask, RepairRecord]:
    """
    执行一轮完整的自动修复准备流程。

    1. 检查仓库和 Git 基准版本。
    2. 更新代码索引。
    3. 理解用户问题并检索相关代码。
    4. 执行 Bug 诊断。
    5. 筛选符合条件的 Bug。
    6. 生成代码补丁。
    7. 验证代码补丁。
    8. 提交人工审核。

    本函数不直接修改源代码。
    源代码只能在人工批准后应用。
    """

    diagnosis_text = "自动修复流程尚未完成。"
    root_cause = None
    patch_diff = None

    try:

        logger.warning(
            "[RepairWorkflow] START. Task ID=%s, Record ID=%s",
            task.id,
            record.id,
        )

        # ----------------------------
        # 1. 获取代码仓库
        # ----------------------------

        logger.warning(
            "[RepairWorkflow][1] Loading repository. Repository ID=%s",
            task.repository_id,
        )

        repository = get_repository(
            db,
            task.repository_id,
        )

        if repository is None:
            raise ValueError(
                f"Repository {task.repository_id} not found"
            )

        if not repository.local_path:
            raise ValueError(
                "Repository local_path is not configured"
            )

        logger.warning(
            "[RepairWorkflow][1] Repository loaded. Path=%s",
            repository.local_path,
        )

        # ----------------------------
        # 2. 检查 Git 分支和 Commit
        # ----------------------------

        logger.warning(
            "[RepairWorkflow][2] Starting Git inspection."
        )

        repository_info = get_repository_info(
            repository.local_path,
        )

        current_branch = repository_info["branch"]
        current_commit = repository_info["current_commit"]

        logger.warning(
            "[RepairWorkflow][2] Git inspection completed. "
            "Branch=%s, Commit=%s",
            current_branch,
            current_commit,
        )

        if (
            task.branch_name
            and current_branch != task.branch_name
        ):
            raise ValueError(
                f"Git branch mismatch. "
                f"Expected {task.branch_name}, "
                f"got {current_branch}"
            )

        if (
            task.base_commit
            and task.base_commit != current_commit
        ):
            raise ValueError(
                "Git base commit has changed. "
                "Please recreate or revalidate the repair task."
            )

        task.branch_name = (
            task.branch_name or current_branch
        )

        task.base_commit = (
            task.base_commit or current_commit
        )

        db.commit()

        db.refresh(task)
        db.refresh(record)

        # ----------------------------
        # 3. 更新代码索引
        # ----------------------------

        logger.warning(
            "[RepairWorkflow][3] Starting repository indexing. "
            "Repository ID=%s",
            task.repository_id,
        )

        index_result = index_repository(
            db=db,
            repository_id=task.repository_id,
        )

        logger.warning(
            "[RepairWorkflow][3] Repository indexing completed. "
            "Scanned=%s, Indexed=%s, Deleted=%s",
            index_result["scanned_count"],
            index_result["indexed_count"],
            index_result["deleted_file_count"],
        )

        # ----------------------------
        # 4. 理解用户问题并检索代码
        # ----------------------------

        logger.warning(
            "[RepairWorkflow][4] Starting problem context retrieval."
        )

        problem_context = (
            retrieve_problem_context_with_understanding(
                db=db,
                repository_id=task.repository_id,
                problem_description=task.description,
            )
        )

        logger.warning(
            "[RepairWorkflow][4] Problem context retrieval completed."
        )

        # ----------------------------
        # 5. 执行 Bug 诊断
        # ----------------------------

        logger.warning(
            "[RepairWorkflow][5] Starting repository diagnosis."
        )

        diagnosis_result = diagnose_repository(
            repository_path=repository.local_path,
            problem_context=problem_context,
        )

        logger.warning(
            "[RepairWorkflow][5] Repository diagnosis returned."
        )

        diagnosis_data = diagnosis_result.get(
            "diagnosis",
            {},
        )

        if not isinstance(diagnosis_data, dict):
            raise ValueError(
                "Invalid diagnosis result"
            )

        findings = diagnosis_data.get(
            "findings",
            [],
        )

        logger.warning(
            "[RepairWorkflow][5] Diagnosis findings count=%s",
            len(findings),
        )

        # ----------------------------
        # 6. 筛选符合条件的 Bug
        # ----------------------------

        finding = select_repair_finding(
            findings
        )

        if finding is None:

            diagnosis_text = format_diagnosis_overview(
                diagnosis_data
            )

            raise ValueError(
                "No repair-eligible findings found. "
                "Manual inspection is required."
            )

        diagnosis_text = format_finding_diagnosis(
            finding
        )

        root_cause = (
            finding.get("root_cause")
            or finding.get("description")
        )

        logger.warning(
            "[RepairWorkflow][6] Finding selected. "
            "Title=%s, Severity=%s, File=%s",
            finding.get("title"),
            finding.get("severity"),
            finding.get("file"),
        )

        # ----------------------------
        # 7. 生成代码补丁
        # ----------------------------

        logger.warning(
            "[RepairWorkflow][7] Starting patch generation."
        )

        patch_result = generate_patch(
            repository_path=repository.local_path,
            finding=finding,
        )

        patch_diff = patch_result.patch_diff

        record.model_name = patch_result.model

        record.target_file = patch_result.target_file

        record.source_file_hash = (
            patch_result.source_file_hash
        )

        logger.warning(
            "[RepairWorkflow][7] Patch generation completed. "
            "Model=%s, Target=%s",
            patch_result.model,
            patch_result.target_file,
        )

        # ----------------------------
        # 8. 验证代码补丁
        # ----------------------------

        logger.warning(
            "[RepairWorkflow][8] Starting patch validation."
        )

        validation_result = validate_patch(
            repository_path=repository.local_path,
            relative_path=patch_result.target_file,
            patch_diff=patch_result.patch_diff,
        )

        logger.warning(
            "[RepairWorkflow][8] Patch validation completed. "
            "Valid=%s",
            validation_result.valid,
        )

        if not validation_result.valid:

            error_detail = validation_result.message

            if validation_result.stderr:
                error_detail += (
                    "\n" + validation_result.stderr
                )

            raise ValueError(
                f"Patch validation failed: {error_detail}"
            )

        # ----------------------------
        # 9. 提交人工审核
        # ----------------------------

        logger.warning(
            "[RepairWorkflow][9] Submitting patch for review."
        )

        task, record = submit_patch_for_review(
            db=db,
            repair_task_id=task.id,
            repair_record_id=record.id,
            diagnosis=diagnosis_text,
            root_cause=root_cause,
            patch_diff=patch_result.patch_diff,
        )

        logger.warning(
            "[RepairWorkflow] COMPLETED. "
            "Task ID=%s, Record ID=%s, Model=%s",
            task.id,
            record.id,
            patch_result.model,
        )

        return task, record

    except Exception as exc:

        logger.exception(
            "[RepairWorkflow] FAILED. Task ID=%s",
            task.id,
        )

        error_message = (
            f"{type(exc).__name__}: {exc}"
        )

        return _finish_failed_attempt(
            db=db,
            task=task,
            record=record,
            diagnosis=diagnosis_text,
            error_message=error_message,
            root_cause=root_cause,
            patch_diff=patch_diff,
        )
