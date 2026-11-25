
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RepairRecord(Base):
    """代码修复过程记录数据模型。"""

    __tablename__ = "repair_records"

    __table_args__ = (
        UniqueConstraint(
            "repair_task_id",
            "attempt_number",
            name="uq_task_attempt",
        ),
    )

    # 主键
    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    # 所属修复任务
    repair_task_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("repair_tasks.id", ondelete="CASCADE"),
        nullable=False,
    )

    # 当前修复轮次
    attempt_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    # 使用的大模型服务商
    llm_provider: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    # 使用的大模型名称
    model_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    # AI 对 Bug 的诊断结果
    diagnosis: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    # 错误原因分析
    root_cause: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # AI 生成的代码补丁
    patch_diff: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # 补丁对应的目标文件
    target_file: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    # 生成补丁时的目标源码 SHA-256
    source_file_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    # 生成补丁时的目标源码 SHA-256
    source_file_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    # 执行的测试命令
    test_command: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # 测试执行输出
    test_output: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # 测试状态
    test_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="not_run",
    )

    # 自动回滚状态
    rollback_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="not_attempted",
        server_default="not_attempted",
    )

    # 自动回滚结果及错误详情
    rollback_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # 本轮修复失败时的错误信息
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # 记录创建时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
