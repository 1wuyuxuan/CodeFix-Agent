
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Response,
    status,
)
from sqlalchemy.orm import Session

from app.db.session import get_db

from app.schemas.repair_task import (
    RepairTaskCreate,
    RepairTaskUpdate,
    RepairTaskRead,
)
from app.schemas.repair_record import RepairRecordRead
from app.schemas.repair import (
    RepairAttemptFinish,
    RepairAttemptResponse,
    RepairReviewReject,
    RepairPatchSubmit,
)

from app.services.repair_service import (
    create_task,
    get_task,
    list_tasks,
    update_task,
    delete_task,
    start_repair_attempt,
    finish_repair_attempt,
    list_repair_records,
    submit_patch_for_review,
    get_pending_review,
    approve_patch_for_application,
    reject_patch_review,
    RepositoryNotFoundError,
    RepairTaskNotFoundError,
    RepairRecordNotFoundError,
    InvalidRepairTaskStateError,
    PatchApplicationError,
)

from app.services.repair_workflow import (
    run_repair_workflow,
)

router = APIRouter(
    prefix="/api/v1/repair-tasks",
    tags=["Repair Tasks"],
)


# 1. 创建修复任务
@router.post(
    "",
    response_model=RepairTaskRead,
    status_code=status.HTTP_201_CREATED,
)
def create_repair_task(
    task_in: RepairTaskCreate,
    db: Session = Depends(get_db),
):
    try:
        return create_task(db, task_in)

    except RepositoryNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


# 2. 分页查询修复任务
@router.get(
    "",
    response_model=list[RepairTaskRead],
)
def read_repair_tasks(
    repository_id: int | None = Query(
        default=None,
        gt=0,
    ),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        min_length=1,
    ),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    try:
        return list_tasks(
            db,
            repository_id=repository_id,
            status=status_filter,
            skip=skip,
            limit=limit,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# 3. 查询单个修复任务
@router.get(
    "/{repair_task_id}",
    response_model=RepairTaskRead,
)
def read_repair_task(
    repair_task_id: int,
    db: Session = Depends(get_db),
):
    try:
        return get_task(db, repair_task_id)

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


# 4. 更新修复任务
@router.patch(
    "/{repair_task_id}",
    response_model=RepairTaskRead,
)
def update_repair_task(
    repair_task_id: int,
    task_in: RepairTaskUpdate,
    db: Session = Depends(get_db),
):
    update_data = task_in.model_dump(
        exclude_unset=True,
        exclude_none=True,
    )

    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No update data provided",
        )

    try:
        return update_task(
            db,
            repair_task_id,
            task_in,
        )

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


# 5. 删除修复任务
@router.delete(
    "/{repair_task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_repair_task(
    repair_task_id: int,
    db: Session = Depends(get_db),
):
    try:
        delete_task(db, repair_task_id)

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return Response(
        status_code=status.HTTP_204_NO_CONTENT
    )


# 6. 启动一轮修复
@router.post(
    "/{repair_task_id}/start",
    response_model=RepairAttemptResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_repair(
    repair_task_id: int,
    db: Session = Depends(get_db),
):
    try:
        task, record = start_repair_attempt(
            db,
            repair_task_id,
        )

        # 启动真正的自动修复工作流
        task, record = run_repair_workflow(
            db=db,
            task=task,
            record=record,
        )

        return {
            "task": task,
            "record": record,
        }

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except InvalidRepairTaskStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


# 7. 提交一轮修复结果
@router.post(
    "/{repair_task_id}/finish",
    response_model=RepairAttemptResponse,
)
def finish_repair(
    repair_task_id: int,
    repair_in: RepairAttemptFinish,
    db: Session = Depends(get_db),
):
    try:
        task, record = finish_repair_attempt(
            db=db,
            repair_task_id=repair_task_id,
            repair_record_id=repair_in.repair_record_id,
            diagnosis=repair_in.diagnosis,
            root_cause=repair_in.root_cause,
            patch_diff=repair_in.patch_diff,
            test_command=repair_in.test_command,
            test_output=repair_in.test_output,
            test_status=repair_in.test_status,
            task_status=repair_in.task_status,
            error_message=repair_in.error_message,
        )

        return {
            "task": task,
            "record": record,
        }

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except RepairRecordNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except InvalidRepairTaskStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


# 8. 查询修复历史
@router.get(
    "/{repair_task_id}/records",
    response_model=list[RepairRecordRead],
)
def read_repair_records(
    repair_task_id: int,
    db: Session = Depends(get_db),
):
    try:
        return list_repair_records(
            db,
            repair_task_id,
        )

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


# 9. 提交补丁进行人工审核
@router.post(
    "/{repair_task_id}/submit-review",
    response_model=RepairAttemptResponse,
)
def submit_repair_patch_for_review(
    repair_task_id: int,
    review_in: RepairPatchSubmit,
    db: Session = Depends(get_db),
):
    try:
        task, record = submit_patch_for_review(
            db=db,
            repair_task_id=repair_task_id,
            repair_record_id=review_in.repair_record_id,
            diagnosis=review_in.diagnosis,
            patch_diff=review_in.patch_diff,
            root_cause=review_in.root_cause,
        )

        return {
            "task": task,
            "record": record,
        }

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except RepairRecordNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except InvalidRepairTaskStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

# 10. 查询待审核补丁
@router.get(
    "/{repair_task_id}/review",
    response_model=RepairAttemptResponse,
)
def read_pending_repair_review(
    repair_task_id: int,
    db: Session = Depends(get_db),
):
    try:
        task, record = get_pending_review(
            db,
            repair_task_id,
        )

        return {
            "task": task,
            "record": record,
        }

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except RepairRecordNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except InvalidRepairTaskStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

# 11. 人工批准补丁并应用
@router.post(
    "/{repair_task_id}/approve",
    response_model=RepairAttemptResponse,
)
def approve_repair_patch(
    repair_task_id: int,
    db: Session = Depends(get_db),
):
    try:
        task, record = approve_patch_for_application(
            db,
            repair_task_id,
        )

        return {
            "task": task,
            "record": record,
        }

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except RepositoryNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except RepairRecordNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except InvalidRepairTaskStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except PatchApplicationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


# 12. 人工拒绝补丁
@router.post(
    "/{repair_task_id}/reject",
    response_model=RepairAttemptResponse,
)
def reject_repair_patch(
    repair_task_id: int,
    review_in: RepairReviewReject,
    db: Session = Depends(get_db),
):
    try:
        task, record = reject_patch_review(
            db,
            repair_task_id,
            review_in.reason,
        )

        return {
            "task": task,
            "record": record,
        }

    except RepairTaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except RepairRecordNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except InvalidRepairTaskStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
