
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from typing import Literal

class RepairRecordCreate(BaseModel):
    """创建修复过程记录的内部模型。"""

    repair_task_id: int = Field(gt=0)

    attempt_number: int = Field(
        default=1,
        gt=0,
    )

    llm_provider: str | None = None

    model_name: str | None = None

    diagnosis: str = Field(
        min_length=1,
    )

    root_cause: str | None = None

    patch_diff: str | None = None

    target_file: str | None = None

    source_file_hash: str | None = None

    test_command: str | None = None

    test_output: str | None = None

    test_status: str = "not_run"

    rollback_status: str = "not_attempted"

    rollback_message: str | None = None

    error_message: str | None = None


class RepairRecordRead(BaseModel):
    """修复过程记录的响应模型。"""

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: int
    repair_task_id: int
    attempt_number: int

    llm_provider: str | None
    model_name: str | None

    diagnosis: str
    root_cause: str | None
    patch_diff: str | None
    target_file: str | None = None

    source_file_hash: str | None = None

    test_command: str | None
    test_output: str | None
    test_status: str

    rollback_status: str
    rollback_message: str | None

    error_message: str | None

    created_at: datetime
