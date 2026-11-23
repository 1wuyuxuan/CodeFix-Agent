
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.crud import repository as repository_crud
from app.schemas.repository import (
    RepositoryCreate,
    RepositoryUpdate,
    RepositoryRead,
)


router = APIRouter(
    prefix="/api/v1/repositories",
    tags=["Repositories"],
)


@router.post(
    "",
    response_model=RepositoryRead,
    status_code=status.HTTP_201_CREATED,
)
def create_repository(
    repository_in: RepositoryCreate,
    db: Session = Depends(get_db),
):
    """创建代码仓库。"""

    return repository_crud.create_repository(db, repository_in)


@router.get(
    "",
    response_model=list[RepositoryRead],
)
def read_repositories(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """分页查询代码仓库。"""

    return repository_crud.get_repositories(
        db,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{repository_id}",
    response_model=RepositoryRead,
)
def read_repository(
    repository_id: int,
    db: Session = Depends(get_db),
):
    """根据 ID 查询代码仓库。"""

    repository = repository_crud.get_repository(db, repository_id)

    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found",
        )

    return repository


@router.patch(
    "/{repository_id}",
    response_model=RepositoryRead,
)
def update_repository(
    repository_id: int,
    repository_in: RepositoryUpdate,
    db: Session = Depends(get_db),
):
    """修改代码仓库。"""

    repository = repository_crud.get_repository(db, repository_id)

    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found",
        )

    update_data = repository_in.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No update data provided",
        )

    for field in ("name", "default_branch"):
        if field in update_data and update_data[field] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{field} cannot be null",
            )

    return repository_crud.update_repository(
        db,
        repository,
        update_data,
    )


@router.delete(
    "/{repository_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_repository(
    repository_id: int,
    db: Session = Depends(get_db),
):
    """删除代码仓库。"""

    repository = repository_crud.get_repository(db, repository_id)

    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found",
        )

    repository_crud.delete_repository(db, repository)

    return Response(status_code=status.HTTP_204_NO_CONTENT)
