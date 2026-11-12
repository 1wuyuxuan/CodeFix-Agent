
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.crud import code_file as code_file_crud
from app.crud import repository as repository_crud
from app.schemas.code_file import CodeFileRead


router = APIRouter(
    prefix="/api/v1",
    tags=["Code Files"],
)


@router.get(
    "/repositories/{repository_id}/files",
    response_model=list[CodeFileRead],
)
def read_code_files(
    repository_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """分页查询指定仓库的代码文件。"""

    # 检查仓库是否存在
    repository = repository_crud.get_repository(
        db,
        repository_id,
    )

    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found",
        )

    # 查询代码文件
    return code_file_crud.get_code_files(
        db,
        repository_id=repository_id,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/repositories/{repository_id}/files/{code_file_id}",
    response_model=CodeFileRead,
)
def read_code_file(
    repository_id: int,
    code_file_id: int,
    db: Session = Depends(get_db),
):
    """查询指定代码文件的详细索引信息。"""

    # 检查仓库是否存在
    repository = repository_crud.get_repository(
        db,
        repository_id,
    )

    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found",
        )

    # 查询代码文件
    code_file = code_file_crud.get_code_file(
        db,
        repository_id=repository_id,
        code_file_id=code_file_id,
    )

    if code_file is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Code file not found",
        )

    return code_file
