
from logging.config import fileConfig
from pathlib import Path
import sys

from alembic import context

# 获取项目根目录
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# 确保 Python 能够导入 app 模块
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# 导入数据库配置
from app.db.base import Base
from app.db.session import DATABASE_URL, engine

# 注册全部数据模型
import app.models


# Alembic 配置对象
config = context.config

# 配置日志
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 获取全部模型的元数据
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """离线模式下生成迁移脚本。"""

    context.configure(
        url=DATABASE_URL.render_as_string(hide_password=True),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式下连接数据库并执行迁移。"""

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
