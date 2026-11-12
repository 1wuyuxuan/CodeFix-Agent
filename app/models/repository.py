
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Repository(Base):
    """代码仓库数据模型。"""

    __tablename__ = "repositories"

    # 主键
    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    # 仓库名称
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # Git 仓库地址
    git_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # 仓库在本地的存储路径
    local_path: Mapped[str | None] = mapped_column(
        String(1024),
        nullable=True,
    )

    # 默认分支
    default_branch: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="main",
    )

    # 当前代码提交版本
    current_commit: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )

    # 仓库处理状态
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending",
        index=True,
    )

    # 创建时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # 更新时间
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
