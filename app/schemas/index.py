from pydantic import BaseModel, Field


class ParseErrorDetail(BaseModel):
    """Python 文件解析错误详情。"""

    file: str
    error_type: str
    error: str


class IndexResult(BaseModel):
    """代码仓库索引结果。"""

    repository_id: int

    scanned_count: int
    indexed_count: int

    new_file_count: int
    updated_file_count: int
    unchanged_file_count: int
    deleted_file_count: int

    python_file_count: int
    python_parse_success_count: int
    python_parse_error_count: int
    python_parse_skipped_count: int

    parse_errors: list[ParseErrorDetail] = Field(
        default_factory=list
    )
