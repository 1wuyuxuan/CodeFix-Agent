import shlex
import hashlib
from pathlib import Path

from app.services.patch_applier import (
    apply_patch,
    rollback_patch,
)

from app.services.test_runner import run_pytest

from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.crud.repository import get_repository
from app.crud.repair_task import (
    create_repair_task,
    get_repair_task,
    get_repair_tasks,
    update_repair_task,
    delete_repair_task,
)
from app.crud.repair_record import get_repair_records

from app.models.repair_task import RepairTask
from app.models.repair_record import RepairRecord

from app.schemas.repair_task import (
    RepairTaskCreate,
    RepairTaskUpdate,
)

from app.services.git_analyzer import get_repository_info

# ============================
# 1. 自定义异常
# ============================

class RepairServiceError(Exception):
    """修复服务基础异常。"""


class RepositoryNotFoundError(RepairServiceError):
    """代码仓库不存在。"""


class RepairTaskNotFoundError(RepairServiceError):
    """修复任务不存在。"""


class RepairRecordNotFoundError(RepairServiceError):
    """修复记录不存在。"""


class InvalidRepairTaskStateError(RepairServiceError):
    """修复任务状态不允许当前操作。"""

class PatchApplicationError(RepairServiceError):
    """代码补丁应用失败。"""

# ============================
# 2. 创建修复任务
# ============================

def create_task(
    db: Session,
    task_in: RepairTaskCreate,
) -> RepairTask:
    """创建修复任务，并检查所属仓库是否存在。"""

    repository = get_repository(
        db,
        task_in.repository_id,
    )

    if repository is None:
        raise RepositoryNotFoundError(
            f"Repository {task_in.repository_id} not found"
        )

    return create_repair_task(
        db,
        task_in,
    )


# ============================
# 3. 查询修复任务
# ============================

def get_task(
    db: Session,
    repair_task_id: int,
) -> RepairTask:
    """根据 ID 获取修复任务。"""

    task = get_repair_task(
        db,
        repair_task_id,
    )

    if task is None:
        raise RepairTaskNotFoundError(
            f"Repair task {repair_task_id} not found"
        )

    return task


def list_tasks(
    db: Session,
    repository_id: int | None = None,
    status: str | None = None,
    skip: int = 0,
    limit: int = 20,
) -> list[RepairTask]:
    """分页查询修复任务。"""

    if skip < 0:
        raise ValueError("skip must be greater than or equal to 0")

    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100")

    return get_repair_tasks(
        db,
        repository_id=repository_id,
        status=status,
        skip=skip,
        limit=limit,
    )


# ============================
# 4. 更新修复任务
# ============================

def update_task(
    db: Session,
    repair_task_id: int,
    task_in: RepairTaskUpdate,
) -> RepairTask:
    """更新修复任务的基本信息。"""

    task = get_task(
        db,
        repair_task_id,
    )

    update_data = task_in.model_dump(
        exclude_unset=True,
        exclude_none=True,
    )

    if not update_data:
        return task

    return update_repair_task(
        db,
        task,
        update_data,
    )


# ============================
# 5. 删除修复任务
# ============================

def delete_task(
    db: Session,
    repair_task_id: int,
) -> None:
    """删除修复任务及其关联的修复记录。"""

    task = get_task(
        db,
        repair_task_id,
    )

    delete_repair_task(
        db,
        task,
    )


# ============================
# 6. 启动一轮修复
# ============================

def start_repair_attempt(
    db: Session,
    repair_task_id: int,
) -> tuple[RepairTask, RepairRecord]:
    """
    启动一轮修复。

    1. 检查任务是否存在。
    2. 检查任务当前状态。
    3. 增加修复尝试次数。
    4. 更新任务状态和开始时间。
    5. 创建对应的修复记录。

    所有数据库修改在同一个事务中完成。
    """

    task = get_task(
        db,
        repair_task_id,
    )

    allowed_start_statuses = {
        "pending",
        "failed",
        "rejected",
    }

    if task.status not in allowed_start_statuses:
        raise InvalidRepairTaskStateError(
            f"Repair task {repair_task_id} "
            f"cannot start from status: {task.status}"
        )

    attempt_number = task.attempt_count + 1

    now = datetime.now(timezone.utc)

    record = RepairRecord(
        repair_task_id=task.id,
        attempt_number=attempt_number,
        diagnosis="Repair attempt started; diagnosis pending.",
        test_status="not_run",
    )

    task.status = "running"
    task.attempt_count = attempt_number
    task.started_at = now
    task.completed_at = None
    task.error_message = None

    try:
        db.add(record)
        db.commit()

        db.refresh(task)
        db.refresh(record)

        return task, record

    except Exception:
        db.rollback()
        raise


# ============================
# 7. 完成一轮修复
# ============================

def finish_repair_attempt(
    db: Session,
    repair_task_id: int,
    repair_record_id: int,
    diagnosis: str,
    root_cause: str | None = None,
    patch_diff: str | None = None,
    test_command: str | None = None,
    test_output: str | None = None,
    test_status: str = "not_run",
    task_status: Literal["completed", "failed"] = "completed",
    error_message: str | None = None,
    rollback_status: Literal[
        "not_attempted",
        "succeeded",
        "failed",
        "unknown",
    ] = "not_attempted",
    rollback_message: str | None = None,
) -> tuple[RepairTask, RepairRecord]:
    """
    保存一轮修复的最终结果。

    同时更新 RepairRecord 和 RepairTask，
    保证两张表的数据一致性。
    """

    if not diagnosis or not diagnosis.strip():
        raise ValueError("diagnosis cannot be empty")



    task = get_task(
        db,
        repair_task_id,
    )

    if task.status not in {"running", "applying"}:
        raise InvalidRepairTaskStateError(
            f"Repair task {repair_task_id} "
            f"cannot finish from status: {task.status}"
        )

    record = db.scalar(
        select(RepairRecord).where(
            RepairRecord.id == repair_record_id,
            RepairRecord.repair_task_id == repair_task_id,
        )
    )

    if record is None:
        raise RepairRecordNotFoundError(
            f"Repair record {repair_record_id} not found "
            f"for task {repair_task_id}"
        )

    if record.attempt_number != task.attempt_count:
        raise InvalidRepairTaskStateError(
            "Repair record does not belong to the current attempt"
        )

    # 检查测试结果
    if task_status == "completed" and test_status != "passed":
        raise ValueError(
            "A repair task can only be completed "
            "when all tests pass"
        )

    now = datetime.now(timezone.utc)

    # 更新修复记录
    record.diagnosis = diagnosis
    record.root_cause = root_cause
    record.patch_diff = patch_diff

    record.test_command = test_command
    record.test_output = test_output
    record.test_status = test_status

    # 保存自动回滚结果
    record.rollback_status = rollback_status
    record.rollback_message = rollback_message

    record.error_message = error_message

    # 更新任务状态
    task.status = task_status
    task.completed_at = now

    task.error_message = (
        error_message if task_status == "failed" else None
    )

    try:
        db.commit()

        db.refresh(task)
        db.refresh(record)

        return task, record

    except Exception:
        db.rollback()
        raise


# ============================
# 8. 查询修复历史
# ============================

def list_repair_records(
    db: Session,
    repair_task_id: int,
) -> list[RepairRecord]:
    """查询指定任务的全部修复历史。"""

    # 先确认任务存在
    get_task(
        db,
        repair_task_id,
    )

    return get_repair_records(
        db,
        repair_task_id,
    )

# ============================
# 9. 提交补丁进行人工审核
# ============================

def submit_patch_for_review(
    db: Session,
    repair_task_id: int,
    repair_record_id: int,
    diagnosis: str,
    patch_diff: str,
    root_cause: str | None = None,
) -> tuple[RepairTask, RepairRecord]:
    """
    保存 AI 生成的补丁，并提交人工审核。

    1. 检查任务是否存在。
    2. 检查任务是否处于 running 状态。
    3. 检查修复记录是否存在。
    4. 检查记录是否属于当前修复轮次。
    5. 保存诊断结果和补丁。
    6. 将任务状态修改为 awaiting_review。
    """

    if not diagnosis or not diagnosis.strip():
        raise ValueError("diagnosis cannot be empty")

    if not patch_diff or not patch_diff.strip():
        raise ValueError("patch_diff cannot be empty")

    task = get_task(
        db,
        repair_task_id,
    )

    if task.status != "running":
        raise InvalidRepairTaskStateError(
            f"Repair task {repair_task_id} "
            f"is not running"
        )

    record = db.scalar(
        select(RepairRecord).where(
            RepairRecord.id == repair_record_id,
            RepairRecord.repair_task_id == repair_task_id,
        )
    )

    if record is None:
        raise RepairRecordNotFoundError(
            f"Repair record {repair_record_id} not found"
        )

    if record.attempt_number != task.attempt_count:
        raise InvalidRepairTaskStateError(
            "Repair record does not belong "
            "to the current attempt"
        )

    # 保存 AI 生成的结果
    record.diagnosis = diagnosis
    record.root_cause = root_cause
    record.patch_diff = patch_diff

    record.test_status = "not_run"
    record.test_command = None
    record.test_output = None

    record.rollback_status = "not_attempted"
    record.rollback_message = None

    record.error_message = None

    # 等待人工审核
    task.status = "awaiting_review"
    task.error_message = None
    task.completed_at = None

    try:
        db.commit()

        db.refresh(task)
        db.refresh(record)

        return task, record

    except Exception:
        db.rollback()
        raise

# ============================
# 10. 查询待审核补丁
# ============================

def get_pending_review(
    db: Session,
    repair_task_id: int,
) -> tuple[RepairTask, RepairRecord]:
    """获取指定任务当前等待审核的补丁。"""

    task = get_task(
        db,
        repair_task_id,
    )

    if task.status != "awaiting_review":
        raise InvalidRepairTaskStateError(
            f"Repair task {repair_task_id} "
            f"is not awaiting review"
        )

    record = db.scalar(
        select(RepairRecord).where(
            RepairRecord.repair_task_id == repair_task_id,
            RepairRecord.attempt_number == task.attempt_count,
        )
    )

    if record is None:
        raise RepairRecordNotFoundError(
            f"Review record for task {repair_task_id} not found"
        )

    if not record.patch_diff:
        raise ValueError(
            "No patch available for review"
        )

    return task, record


# ============================
# 11. 人工批准并应用补丁
# ============================

def _extract_patch_target_file(
    patch_diff: str,
) -> str:
    """从 Git Diff 文件头提取目标文件路径。"""

    if not patch_diff or not patch_diff.strip():
        raise ValueError("Patch content cannot be empty")

    headers = [
        line
        for line in patch_diff.splitlines()
        if line.startswith("diff --git ")
    ]

    if len(headers) != 1:
        raise ValueError(
            "Patch must modify exactly one file"
        )

    try:
        parts = shlex.split(headers[0])

    except ValueError as exc:
        raise ValueError(
            "Invalid Git diff header"
        ) from exc

    if len(parts) != 4:
        raise ValueError("Invalid Git diff header")

    old_path = parts[2]
    new_path = parts[3]

    if (
        not old_path.startswith("a/")
        or not new_path.startswith("b/")
        or old_path[2:] != new_path[2:]
    ):
        raise ValueError(
            "Patch contains inconsistent file paths"
        )

    return old_path[2:]

def verify_source_file_hash(
    repository_path: str | Path,
    target_file: str,
    expected_hash: str,
) -> bool:
    """
    检查目标源码是否与生成补丁时保持一致。
    """

    if not expected_hash:
        raise ValueError(
            "Source file hash is missing. "
            "Please regenerate the patch."
        )

    root = Path(repository_path).expanduser().resolve()

    target = (root / target_file).resolve()

    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Target file is outside the repository."
        ) from exc

    if not target.is_file():
        raise FileNotFoundError(
            f"Target source file does not exist: {target_file}"
        )

    current_hash = hashlib.sha256(
        target.read_bytes()
    ).hexdigest()

    return current_hash == expected_hash

def approve_patch_for_application(
    db: Session,
    repair_task_id: int,
) -> tuple[RepairTask, RepairRecord]:
    """
    人工批准补丁并将其应用到本地仓库。

    1. 检查任务是否等待审核。
    2. 获取当前修复记录。
    3. 获取目标仓库路径。
    4. 从 Git Diff 中提取目标文件。
    5. 将任务状态修改为 applying。
    6. 验证并应用补丁。
    7. 保存应用结果。
    """

    task, record = get_pending_review(
        db,
        repair_task_id,
    )

    repository = get_repository(
        db,
        task.repository_id,
    )

    if repository is None:
        raise RepositoryNotFoundError(
            f"Repository {task.repository_id} not found"
        )

    if not repository.local_path:
        raise ValueError(
            "Repository local_path is not configured"
        )

    # 检查补丁生成后仓库是否发生变化
    repository_info = get_repository_info(
        repository.local_path,
    )

    if (
            task.branch_name
            and repository_info["branch"] != task.branch_name
    ):
        raise PatchApplicationError(
            "Git branch changed after patch generation."
        )

    if (
            task.base_commit
            and repository_info["current_commit"] != task.base_commit
    ):
        raise PatchApplicationError(
            "Git commit changed after patch generation. "
            "Please regenerate the patch."
        )

    target_file = _extract_patch_target_file(
        record.patch_diff
    )
    # 检查补丁记录中的目标文件是否一致
    if not record.target_file:
        raise PatchApplicationError(
            "Target file information is missing. "
            "Please regenerate the patch."
        )

    if record.target_file != target_file:
        raise PatchApplicationError(
            "Patch target file does not match "
            "the recorded target file."
        )

    # 检查目标源码是否发生变化
    try:
        source_matches = verify_source_file_hash(
            repository_path=repository.local_path,
            target_file=record.target_file,
            expected_hash=record.source_file_hash,
        )

    except (ValueError, FileNotFoundError) as exc:
        raise PatchApplicationError(
            f"Source file verification failed: {exc}"
        ) from exc

    if not source_matches:
        raise PatchApplicationError(
            "Source file has changed since patch generation. "
            "Please regenerate the patch."
        )

    # 先持久化应用状态，避免应用过程中任务仍显示待审核
    task.status = "applying"
    task.error_message = None

    try:
        db.commit()
        db.refresh(task)

    except Exception:
        db.rollback()
        raise


    # 使用已有补丁应用模块
    try:
        result = apply_patch(
            repository_path=repository.local_path,
            relative_path=target_file,
            patch_diff=record.patch_diff,
        )

    except Exception as exc:
        # 补丁应用过程中发生意外异常
        # 此时无法确定源码是否已经发生变化

        error_message = (
            "Patch application raised an unexpected exception: "
            f"{type(exc).__name__}: {exc}. "
            "The patch application outcome is unknown. "
            "Manual inspection is required."
        )

        rollback_message = (
            "Automatic rollback was not attempted because "
            "the patch application outcome is unknown. "
            "Manual inspection is required."
        )

        # 保存失败结果，并将任务状态从 applying 修改为 failed
        finish_repair_attempt(
            db=db,
            repair_task_id=repair_task_id,
            repair_record_id=record.id,
            diagnosis=record.diagnosis,
            root_cause=record.root_cause,
            patch_diff=record.patch_diff,
            test_command=None,
            test_output=error_message,
            test_status="not_run",
            task_status="failed",
            error_message=error_message,
            rollback_status="not_attempted",
            rollback_message=rollback_message,
        )

        # 向上层抛出统一的业务异常
        raise PatchApplicationError(
            error_message
        ) from exc


    # 补丁应用结果未知，不能恢复待审核状态
    if getattr(result, "outcome_unknown", False):

        error_message = (
            f"{result.message}. "
            "The patch application outcome is unknown. "
            "Manual inspection is required."
        )

        rollback_message = (
            "Automatic rollback was not attempted because "
            "the patch application outcome is unknown. "
            "Manual inspection is required."
        )

        finish_repair_attempt(
            db=db,
            repair_task_id=repair_task_id,
            repair_record_id=record.id,
            diagnosis=record.diagnosis,
            root_cause=record.root_cause,
            patch_diff=record.patch_diff,
            test_command=None,
            test_output=error_message,
            test_status="not_run",
            task_status="failed",
            error_message=error_message,
            rollback_status="not_attempted",
            rollback_message=rollback_message,
        )

        raise PatchApplicationError(
            error_message
        )


    # 补丁应用失败，恢复待审核状态
    if not result.applied:
        task.status = "awaiting_review"
        task.error_message = result.message
        record.error_message = result.message

        try:
            db.commit()
            db.refresh(task)
            db.refresh(record)

        except Exception:
            db.rollback()
            raise

        raise PatchApplicationError(
            result.message
        )


    # 补丁应用成功，开始自动执行测试

    # 初始化自动回滚状态
    rollback_status = "not_attempted"
    rollback_message = None

    try:
        test_result = run_pytest(
            repository.local_path,
        )

    except Exception as exc:
        # 测试执行过程发生意外异常
        # 仍然触发后续自动回滚
        test_status = "failed"

        test_command = "python -m pytest -q (runner exception)"

        test_output = (
            "Test runner raised an unexpected exception: "
            f"{type(exc).__name__}: {exc}"
        )

        error_message = (
            "Automated test execution failed unexpectedly: "
            f"{type(exc).__name__}: {exc}."
        )

    else:
        test_command = test_result.command

        # 根据测试结果确定测试状态
        if test_result.timed_out:
            test_status = "timeout"
            error_message = "Automated tests timed out."

        elif not test_result.passed:
            test_status = "failed"
            error_message = (
                "Automated tests failed with exit code "
                f"{test_result.return_code}."
            )

        else:
            test_status = "passed"
            error_message = None

        # 保存原始测试输出
        test_output = test_result.output or ""

    # 3. 测试失败或超时时，自动尝试回滚补丁
    if test_status != "passed":

        try:
            rollback_result = rollback_patch(
                repository_path=repository.local_path,
                relative_path=target_file,
                patch_diff=record.patch_diff,
            )

            # 优先判断回滚结果是否未知
            if getattr(rollback_result, "outcome_unknown", False):

                rollback_status = "unknown"

                rollback_message = (
                    "Automatic rollback outcome is unknown. "
                    "The repository may contain partially "
                    "or fully applied changes. "
                    f"Reason: {rollback_result.message}. "
                    "Manual inspection is required."
                )

                if rollback_result.stderr:
                    rollback_message += (
                        f" Details: {rollback_result.stderr}"
                    )


            elif rollback_result.applied:

                rollback_status = "succeeded"

                rollback_message = (
                    "Automatic rollback succeeded. "
                    "The applied patch has been reverted."
                )

            else:

                rollback_status = "failed"

                rollback_message = (
                    "Automatic rollback failed: "
                    f"{rollback_result.message}. "
                    "Manual intervention is required."
                )

                if rollback_result.stderr:
                    rollback_message += (
                        f" Details: {rollback_result.stderr}"
                    )

        except Exception as exc:

            # 出现意外异常时，不能确定源码是否已经恢复
            rollback_status = "unknown"

            rollback_message = (
                "Automatic rollback raised an unexpected "
                f"exception: {type(exc).__name__}: {exc}. "
                "The rollback outcome is unknown. "
                "Manual inspection is required."
            )

        # 4. 将回滚结果追加到测试日志
        test_output += (
                "\n\n[Automatic Rollback]\n"
                + rollback_message
        )

        # 5. 同时记录测试失败和回滚结果
        error_message = (
            f"{error_message} {rollback_message}"
        )


    # 6. 根据测试结果确定任务最终状态
    task_status = (
        "completed"
        if test_status == "passed"
        else "failed"
    )

    # 7. 保存本轮修复、测试和回滚结果
    try:
        return finish_repair_attempt(
            db=db,
            repair_task_id=repair_task_id,
            repair_record_id=record.id,
            diagnosis=record.diagnosis,
            root_cause=record.root_cause,
            patch_diff=record.patch_diff,
            test_command=test_command,
            test_output=test_output,
            test_status=test_status,
            task_status=task_status,
            error_message=error_message,
            rollback_status=rollback_status,
            rollback_message=rollback_message,
        )

    except Exception as persist_exc:

        persistence_error = (
            "Failed to persist the final repair result: "
            f"{type(persist_exc).__name__}: {persist_exc}"
        )

        # 1. 恢复数据库会话，并重新确认实际任务状态
        try:
            db.rollback()
            db.refresh(task)
            db.refresh(record)

        except Exception as state_exc:
            raise PatchApplicationError(
                "Final repair result persistence failed. "
                "The database state could not be verified. "
                "The patch may still be applied. "
                "Manual inspection is required. "
                f"Persistence error: {persistence_error}. "
                f"State verification error: {state_exc}"
            ) from state_exc

        # 2. 如果数据库实际上已经提交成功，不再执行回滚
        if (
                task.status == "completed"
                and record.test_status == "passed"
        ):
            return task, record

        # 3. 确认任务仍处于 applying 状态
        if task.status != "applying":
            raise PatchApplicationError(
                "Final repair result persistence failed. "
                f"Current task status is {task.status}. "
                "Cannot safely determine whether rollback is required. "
                "Manual inspection is required."
            ) from persist_exc

        # 4. 只有之前没有尝试过回滚，才执行新的回滚
        if rollback_status == "not_attempted":

            try:
                rollback_result = rollback_patch(
                    repository_path=repository.local_path,
                    relative_path=target_file,
                    patch_diff=record.patch_diff,
                )

                # 优先判断回滚结果是否未知
                if getattr(
                        rollback_result,
                        "outcome_unknown",
                        False,
                ):
                    rollback_status = "unknown"

                    rollback_message = (
                        "Automatic rollback outcome is unknown. "
                        f"Reason: {rollback_result.message}. "
                        "Manual inspection is required."
                    )

                elif rollback_result.applied:
                    rollback_status = "succeeded"

                    rollback_message = (
                        "Automatic rollback succeeded because "
                        "final repair result persistence failed."
                    )

                else:
                    rollback_status = "failed"

                    rollback_message = (
                        "Automatic rollback failed: "
                        f"{rollback_result.message}. "
                        "Manual intervention is required."
                    )

                    if rollback_result.stderr:
                        rollback_message += (
                            f" Details: {rollback_result.stderr}"
                        )

            except Exception as rollback_exc:
                rollback_status = "unknown"

                rollback_message = (
                    "Automatic rollback raised an unexpected exception: "
                    f"{type(rollback_exc).__name__}: {rollback_exc}. "
                    "The rollback outcome is unknown. "
                    "Manual inspection is required."
                )

        else:
            # 此前已经尝试过回滚，保留原来的回滚结果
            # 避免重复撤销补丁
            pass

        # 5. 记录数据库保存异常和自动回滚结果
        recovery_output = test_output or ""

        recovery_output += (
                "\n\n[Persistence Recovery]\n"
                + persistence_error
        )

        recovery_output += (
                "\n\n[Automatic Rollback]\n"
                + rollback_message
        )

        recovery_error_parts = [
            part
            for part in (
                error_message,
                persistence_error,
                rollback_message,
            )
            if part
        ]

        recovery_error_message = " ".join(
            recovery_error_parts
        )

        # 6. 再次保存失败状态和回滚结果
        try:
            return finish_repair_attempt(
                db=db,
                repair_task_id=repair_task_id,
                repair_record_id=record.id,
                diagnosis=record.diagnosis,
                root_cause=record.root_cause,
                patch_diff=record.patch_diff,
                test_command=test_command,
                test_output=recovery_output,
                test_status=test_status,
                task_status="failed",
                error_message=recovery_error_message,
                rollback_status=rollback_status,
                rollback_message=rollback_message,
            )

        except Exception as recovery_exc:
            db.rollback()

            raise PatchApplicationError(
                "The repair result could not be persisted. "
                f"{persistence_error} "
                f"{rollback_message} "
                "Recovery status could not be saved. "
                "Manual inspection is required."
            ) from recovery_exc


# ============================
# 12. 人工拒绝补丁
# ============================

def reject_patch_review(
    db: Session,
    repair_task_id: int,
    reason: str,
) -> tuple[RepairTask, RepairRecord]:
    """
    人工拒绝当前补丁并保存拒绝原因。

    1. 检查拒绝原因。
    2. 检查任务是否等待审核。
    3. 获取当前修复记录。
    4. 保存拒绝原因。
    5. 将任务状态修改为 rejected。
    """

    if not reason or not reason.strip():
        raise ValueError(
            "Rejection reason cannot be empty"
        )

    task, record = get_pending_review(
        db,
        repair_task_id,
    )

    reason = reason.strip()

    task.status = "rejected"
    task.error_message = reason

    record.error_message = reason

    try:
        db.commit()

        db.refresh(task)
        db.refresh(record)

        return task, record

    except Exception:
        db.rollback()
        raise
