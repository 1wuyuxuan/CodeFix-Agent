from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.repair_task import RepairTaskRead
from app.schemas.repair_record import RepairRecordRead


class RepairAttemptFinish(BaseModel):
    """提交一轮修复结果的请求模型。"""

    repair_record_id: int = Field(gt=0)

    diagnosis: str = Field(min_length=1)

    root_cause: str | None = None

    patch_diff: str | None = None

    test_command: str | None = None

    test_output: str | None = None

    test_status: Literal[
        "not_run",
        "failed",
        "timeout",
    ] = "not_run"

    task_status: Literal[
        "failed",
    ] = "failed"

    error_message: str | None = None


class RepairAttemptResponse(BaseModel):
    """修复任务及本轮修复记录的响应模型。"""

    task: RepairTaskRead

    record: RepairRecordRead

class RepairReviewReject(BaseModel):
    """人工拒绝代码补丁的请求模型。"""

    reason: str = Field(
        min_length=1,
        max_length=2000,
    )

class RepairPatchSubmit(BaseModel):
    """提交 AI 生成补丁进行人工审核的请求模型。"""

    repair_record_id: int = Field(gt=0)

    diagnosis: str = Field(
        min_length=1,
    )

    patch_diff: str = Field(
        min_length=1,
    )

    root_cause: str | None = None