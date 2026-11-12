
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CodeFile(Base):
    """代码文件索引数据模型。"""

    __tablename__ = "code_files"

    __table_args__ = (
        UniqueConstraint(
            "repository_id",
            "relative_path",
            name="uq_repository_file_path",
        ),
    )

    # 主键
    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    # 所属代码仓库
    repository_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )

    # 相对于仓库根目录的文件路径
    relative_path: Mapped[str] = mapped_column(
        String(1024),
        nullable=False,
    )

    # 编程语言
    language: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="unknown",
    )

    # 文件大小，单位为字节
    file_size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # 文件内容 SHA-256 哈希值
    content_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    # 提取的函数和类等代码结构
    symbols: Mapped[list[dict]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )

    # 文件导入的模块
    imports: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )

    # 索引创建时间
    indexed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
