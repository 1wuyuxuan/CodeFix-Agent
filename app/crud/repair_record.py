
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.repair_record import RepairRecord
from app.schemas.repair_record import RepairRecordCreate


def create_repair_record(
    db: Session,
    record_in: RepairRecordCreate,
) -> RepairRecord:
    """创建代码修复过程记录。"""

    db_record = RepairRecord(
        **record_in.model_dump()
    )

    try:
        db.add(db_record)
        db.commit()
        db.refresh(db_record)

        return db_record

    except Exception:
        db.rollback()
        raise


def get_repair_record(
    db: Session,
    repair_task_id: int,
    repair_record_id: int,
) -> RepairRecord | None:
    """根据任务 ID 和记录 ID 查询修复记录。"""

    statement = select(RepairRecord).where(
        RepairRecord.repair_task_id == repair_task_id,
        RepairRecord.id == repair_record_id,
    )

    return db.scalars(statement).first()


def get_repair_records(
    db: Session,
    repair_task_id: int,
) -> list[RepairRecord]:
    """查询指定任务的全部修复记录。"""

    statement = (
        select(RepairRecord)
        .where(
            RepairRecord.repair_task_id == repair_task_id
        )
        .order_by(
            RepairRecord.attempt_number.asc(),
            RepairRecord.id.asc(),
        )
    )

    return list(db.scalars(statement).all())


def delete_repair_records(
    db: Session,
    repair_task_id: int,
) -> int:
    """删除指定任务的全部修复记录。"""

    statement = delete(RepairRecord).where(
        RepairRecord.repair_task_id == repair_task_id
    )

    try:
        result = db.execute(statement)
        deleted_count = result.rowcount or 0

        db.commit()

        return deleted_count

    except Exception:
        db.rollback()
        raise
