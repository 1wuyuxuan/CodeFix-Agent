
from sqlalchemy.orm import Session

from app.models.code_file import CodeFile


def get_code_files(
    db: Session,
    repository_id: int,
    skip: int = 0,
    limit: int = 100,
):
    """分页查询指定仓库的代码文件。"""

    return (
        db.query(CodeFile)
        .filter(CodeFile.repository_id == repository_id)
        .order_by(CodeFile.relative_path.asc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_code_file(
    db: Session,
    repository_id: int,
    code_file_id: int,
):
    """根据仓库 ID 和文件 ID 查询代码文件。"""

    return (
        db.query(CodeFile)
        .filter(
            CodeFile.repository_id == repository_id,
            CodeFile.id == code_file_id,
        )
        .first()
    )


def upsert_code_file(
    db: Session,
    repository_id: int,
    file_data: dict,
):
    """新增或更新单个代码文件索引。"""

    records = upsert_code_files(
        db,
        repository_id,
        [file_data],
    )

    return records[0]


def upsert_code_files(
    db: Session,
    repository_id: int,
    files: list[dict],
):
    """批量新增或更新代码文件索引。"""

    if not files:
        return []

    try:
        existing_records = (
            db.query(CodeFile)
            .filter(CodeFile.repository_id == repository_id)
            .all()
        )

        existing_by_path = {
            record.relative_path: record
            for record in existing_records
        }

        result = []

        for file_data in files:
            relative_path = file_data["relative_path"]

            record = existing_by_path.get(relative_path)

            if record is not None:
                # 文件已存在，更新索引信息
                for field in (
                    "language",
                    "file_size",
                    "content_hash",
                    "symbols",
                    "imports",
                ):
                    if field in file_data:
                        setattr(record, field, file_data[field])

            else:
                # 文件不存在，创建新的索引记录
                record = CodeFile(
                    repository_id=repository_id,
                    relative_path=relative_path,
                    language=file_data.get("language", "unknown"),
                    file_size=file_data.get("file_size", 0),
                    content_hash=file_data.get("content_hash"),
                    symbols=file_data.get("symbols", []),
                    imports=file_data.get("imports", []),
                )

                db.add(record)
                existing_by_path[relative_path] = record

            result.append(record)

        db.flush()
        db.commit()

        for record in result:
            db.refresh(record)

        return result

    except Exception:
        db.rollback()
        raise

def get_all_code_files(
    db: Session,
    repository_id: int,
):
    """获取指定仓库的全部代码文件记录。"""

    return (
        db.query(CodeFile)
        .filter(CodeFile.repository_id == repository_id)
        .all()
    )

def delete_code_files(
    db: Session,
    repository_id: int,
    relative_paths: list[str],
) -> int:
    """删除指定仓库中已经不存在的代码文件记录。"""

    if not relative_paths:
        return 0

    try:
        deleted_count = (
            db.query(CodeFile)
            .filter(
                CodeFile.repository_id == repository_id,
                CodeFile.relative_path.in_(relative_paths),
            )
            .delete(synchronize_session=False)
        )

        db.commit()

        return deleted_count

    except Exception:
        db.rollback()
        raise