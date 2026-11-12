
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CodeFileRead(BaseModel):
    """代码文件索引响应模型。"""

    id: int
    repository_id: int
    relative_path: str
    language: str
    file_size: int
    content_hash: str | None
    symbols: list[dict]
    imports: list[str]
    indexed_at: datetime

    model_config = ConfigDict(from_attributes=True)
