
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.crud import repository as repository_crud
from app.services.indexer import index_repository
from app.schemas.index import IndexResult


router = APIRouter(
    prefix="/api/v1/repositories",
    tags=["Indexing"],
)


@router.post(
    "/{repository_id}/index",
    response_model=IndexResult,
    status_code=status.HTTP_200_OK,
)
def run_repository_index(
    repository_id: int,
    db: Session = Depends(get_db),
):
    """执行指定代码仓库的增量索引。"""

    # 1. 检查仓库是否存在
    repository = repository_crud.get_repository(
        db,
        repository_id,
    )

    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found",
        )

    # 2. 检查仓库本地路径
    if not repository.local_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Repository local path is not configured",
        )

    # 3. 执行增量索引
    try:
        result = index_repository(
            db,
            repository_id,
        )

    except (FileNotFoundError, NotADirectoryError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return result
