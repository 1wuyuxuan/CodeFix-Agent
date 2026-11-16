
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
