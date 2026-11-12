
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RepositoryCreate(BaseModel):
    """创建代码仓库时的请求数据。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=255)
    git_url: str | None = None
    local_path: str | None = Field(default=None, max_length=1024)
    default_branch: str = Field(default="main", min_length=1, max_length=100)


class RepositoryUpdate(BaseModel):
    """修改代码仓库时的请求数据。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=255)
    git_url: str | None = None
    local_path: str | None = Field(default=None, max_length=1024)
    default_branch: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )


class RepositoryRead(BaseModel):
    """代码仓库的响应数据。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    git_url: str | None
    local_path: str | None
    default_branch: str
    current_commit: str | None
    status: str
    created_at: datetime
    updated_at: datetime
