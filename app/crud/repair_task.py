
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.repair_task import RepairTask
from app.schemas.repair_task import RepairTaskCreate


def create_repair_task(
    db: Session,
    task_in: RepairTaskCreate,
) -> RepairTask:
    """创建代码修复任务。"""

    db_task = RepairTask(**task_in.model_dump())

    try:
        db.add(db_task)
        db.commit()
        db.refresh(db_task)

        return db_task

    except Exception:
        db.rollback()
        raise


def get_repair_task(
    db: Session,
    repair_task_id: int,
) -> RepairTask | None:
    """根据 ID 查询修复任务。"""

    return db.get(
        RepairTask,
        repair_task_id,
    )


def get_repair_tasks(
    db: Session,
    repository_id: int | None = None,
    status: str | None = None,
    skip: int = 0,
    limit: int = 20,
) -> list[RepairTask]:
    """分页查询修复任务。"""

    statement = select(RepairTask)

    if repository_id is not None:
        statement = statement.where(
            RepairTask.repository_id == repository_id
        )

    if status is not None:
        statement = statement.where(
            RepairTask.status == status
        )

    statement = (
        statement
        .order_by(
            RepairTask.created_at.desc(),
            RepairTask.id.desc(),
        )
        .offset(skip)
        .limit(limit)
    )

    return list(db.scalars(statement).all())


def update_repair_task(
    db: Session,
    db_task: RepairTask,
    update_data: dict,
) -> RepairTask:
    """更新修复任务信息。"""

    for field, value in update_data.items():
        setattr(db_task, field, value)

    try:
        db.commit()
        db.refresh(db_task)

        return db_task

    except Exception:
        db.rollback()
        raise


def delete_repair_task(
    db: Session,
    db_task: RepairTask,
) -> None:
    """删除修复任务。"""

    try:
        db.delete(db_task)
        db.commit()

    except Exception:
        db.rollback()
        raise
