
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.repository import Repository
from app.schemas.repository import RepositoryCreate


def create_repository(
    db: Session,
    repository_in: RepositoryCreate,
) -> Repository:
    """创建代码仓库。"""

    db_repository = Repository(**repository_in.model_dump())

    db.add(db_repository)
    db.commit()
    db.refresh(db_repository)

    return db_repository


def get_repository(
    db: Session,
    repository_id: int,
) -> Repository | None:
    """根据 ID 查询代码仓库。"""

    return db.get(Repository, repository_id)


def get_repositories(
    db: Session,
    skip: int = 0,
    limit: int = 20,
) -> list[Repository]:
    """分页查询代码仓库。"""

    statement = (
        select(Repository)
        .order_by(Repository.created_at.desc(), Repository.id.desc())
        .offset(skip)
        .limit(limit)
    )

    return list(db.scalars(statement).all())


def update_repository(
    db: Session,
    db_repository: Repository,
    update_data: dict,
) -> Repository:
    """修改代码仓库信息。"""

    for field, value in update_data.items():
        setattr(db_repository, field, value)

    db.commit()
    db.refresh(db_repository)

    return db_repository


def delete_repository(
    db: Session,
    db_repository: Repository,
) -> None:
    """删除代码仓库。"""

    db.delete(db_repository)
    db.commit()
