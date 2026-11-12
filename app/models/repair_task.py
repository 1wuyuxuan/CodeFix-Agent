
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RepairTask(Base):
    """代码修复任务数据模型。"""

    __tablename__ = "repair_tasks"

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
        index=True,
    )

    # 任务标题
    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # 用户提交的 Bug 描述
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    # 任务状态
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending",
        index=True,
    )

    # 任务优先级
    priority: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="medium",
    )

    # 本次任务针对的 Git 分支
    branch_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    # 本次分析所依据的 Git Commit
    base_commit: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )

    # 修复尝试次数
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # 任务失败时的错误信息
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # 任务创建时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # 任务更新时间
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # 任务开始时间
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # 任务完成时间
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
