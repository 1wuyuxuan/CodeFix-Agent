
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


RepairPriority = Literal[
    "low",
    "medium",
    "high",
]


class RepairTaskCreate(BaseModel):
    """创建代码修复任务的请求模型。"""

    repository_id: int = Field(gt=0)

    title: str = Field(
        min_length=1,
        max_length=255,
    )

    description: str = Field(
        min_length=1,
    )

    priority: RepairPriority = "medium"

    branch_name: str | None = Field(
        default=None,
        max_length=100,
    )

    base_commit: str | None = Field(
        default=None,
        max_length=40,
    )


class RepairTaskUpdate(BaseModel):
    """更新代码修复任务的请求模型。"""

    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    description: str | None = Field(
        default=None,
        min_length=1,
    )

    priority: RepairPriority | None = None


class RepairTaskRead(BaseModel):
    """代码修复任务的响应模型。"""

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: int
    repository_id: int
    title: str
    description: str
    status: str
    priority: str

    branch_name: str | None
    base_commit: str | None

    attempt_count: int
    error_message: str | None

    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
