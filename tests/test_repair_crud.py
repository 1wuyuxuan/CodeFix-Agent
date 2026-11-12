
import pytest

from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base

# 导入全部模型，确保表结构注册到 Base.metadata
from app.models.repository import Repository
from app.models.code_file import CodeFile
from app.models.repair_task import RepairTask
from app.models.repair_record import RepairRecord

from app.schemas.repair_task import RepairTaskCreate
from app.schemas.repair_record import RepairRecordCreate

from app.crud.repair_task import (
    create_repair_task,
    get_repair_task,
    get_repair_tasks,
    update_repair_task,
    delete_repair_task,
)

from app.crud.repair_record import (
    create_repair_record,
    get_repair_record,
    get_repair_records,
    delete_repair_records,
)


# ============================
# 1. 测试数据库配置
# ============================

@pytest.fixture
def db_session():

    engine = create_engine(
        "sqlite://",
        connect_args={
            "check_same_thread": False,
        },
        poolclass=StaticPool,
    )

    # 开启 SQLite 外键约束
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(
        dbapi_connection,
        connection_record,
    ):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        yield db

    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


# ============================
# 2. 测试辅助函数
# ============================

def create_test_repository(
    db,
    name="test-repository",
):
    """创建测试用代码仓库。"""

    repository = Repository(
        name=name,
        default_branch="main",
    )

    db.add(repository)
    db.commit()
    db.refresh(repository)

    return repository


def create_test_task(
    db,
    repository_id,
    title="Test repair task",
):
    """创建测试用修复任务。"""

    task_in = RepairTaskCreate(
        repository_id=repository_id,
        title=title,
        description="Test bug description",
    )

    return create_repair_task(db, task_in)


# ============================
# 3. RepairTask CRUD 测试
# ============================

def test_create_and_get_repair_task(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    assert task.id is not None
    assert task.repository_id == repository.id
    assert task.title == "Test repair task"
    assert task.status == "pending"
    assert task.priority == "medium"
    assert task.attempt_count == 0

    result = get_repair_task(
        db_session,
        task.id,
    )

    assert result is not None
    assert result.id == task.id

    assert get_repair_task(
        db_session,
        999999,
    ) is None


def test_get_repair_tasks_filters_and_pagination(
    db_session,
):

    repository_a = create_test_repository(
        db_session,
        "repository-a",
    )

    repository_b = create_test_repository(
        db_session,
        "repository-b",
    )

    task_a1 = create_test_task(
        db_session,
        repository_a.id,
        "Task A1",
    )

    task_a2 = create_test_task(
        db_session,
        repository_a.id,
        "Task A2",
    )

    task_b1 = create_test_task(
        db_session,
        repository_b.id,
        "Task B1",
    )

    # 修改任务状态
    update_repair_task(
        db_session,
        task_a1,
        {"status": "completed"},
    )

    # 按仓库筛选
    repository_tasks = get_repair_tasks(
        db_session,
        repository_id=repository_a.id,
    )

    assert len(repository_tasks) == 2
    assert all(
        task.repository_id == repository_a.id
        for task in repository_tasks
    )

    # 按状态筛选
    completed_tasks = get_repair_tasks(
        db_session,
        status="completed",
    )

    assert len(completed_tasks) == 1
    assert completed_tasks[0].id == task_a1.id

    # 同时按仓库和状态筛选
    filtered_tasks = get_repair_tasks(
        db_session,
        repository_id=repository_a.id,
        status="completed",
    )

    assert len(filtered_tasks) == 1
    assert filtered_tasks[0].id == task_a1.id

    # 分页查询
    paged_tasks = get_repair_tasks(
        db_session,
        repository_id=repository_a.id,
        skip=1,
        limit=1,
    )

    assert len(paged_tasks) == 1

    # 确认另一个仓库的任务不受影响
    assert get_repair_task(
        db_session,
        task_b1.id,
    ) is not None


def test_update_repair_task(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    updated_task = update_repair_task(
        db_session,
        task,
        {
            "title": "Updated task",
            "priority": "high",
        },
    )

    assert updated_task.title == "Updated task"
    assert updated_task.priority == "high"

    # 确认数据库中的数据也已更新
    result = get_repair_task(
        db_session,
        task.id,
    )

    assert result.title == "Updated task"
    assert result.priority == "high"


def test_delete_repair_task(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task_id = task.id

    delete_repair_task(
        db_session,
        task,
    )

    assert get_repair_task(
        db_session,
        task_id,
    ) is None


# ============================
# 4. RepairRecord CRUD 测试
# ============================

def test_create_and_get_repair_record(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    record_in = RepairRecordCreate(
        repair_task_id=task.id,
        diagnosis="Potential null pointer error",
    )

    record = create_repair_record(
        db_session,
        record_in,
    )

    assert record.id is not None
    assert record.repair_task_id == task.id
    assert record.attempt_number == 1
    assert record.diagnosis == "Potential null pointer error"
    assert record.test_status == "not_run"

    result = get_repair_record(
        db_session,
        task.id,
        record.id,
    )

    assert result is not None
    assert result.id == record.id

    # 不能通过其他任务 ID 查询该记录
    assert get_repair_record(
        db_session,
        999999,
        record.id,
    ) is None


def test_get_repair_records_ordered_and_scoped(
    db_session,
):

    repository = create_test_repository(db_session)

    task_a = create_test_task(
        db_session,
        repository.id,
        "Task A",
    )

    task_b = create_test_task(
        db_session,
        repository.id,
        "Task B",
    )

    # 按非连续顺序创建修复记录
    for attempt in [3, 1, 2]:

        record_in = RepairRecordCreate(
            repair_task_id=task_a.id,
            attempt_number=attempt,
            diagnosis=f"Attempt {attempt}",
        )

        create_repair_record(
            db_session,
            record_in,
        )

    # 为另一个任务创建记录
    create_repair_record(
        db_session,
        RepairRecordCreate(
            repair_task_id=task_b.id,
            diagnosis="Task B diagnosis",
        ),
    )

    records = get_repair_records(
        db_session,
        task_a.id,
    )

    assert len(records) == 3

    assert [
        record.attempt_number
        for record in records
    ] == [1, 2, 3]

    assert all(
        record.repair_task_id == task_a.id
        for record in records
    )


def test_delete_repair_records(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    for attempt in [1, 2]:

        create_repair_record(
            db_session,
            RepairRecordCreate(
                repair_task_id=task.id,
                attempt_number=attempt,
                diagnosis=f"Attempt {attempt}",
            ),
        )

    deleted_count = delete_repair_records(
        db_session,
        task.id,
    )

    assert deleted_count == 2

    assert get_repair_records(
        db_session,
        task.id,
    ) == []

    # 重复删除不应报错
    assert delete_repair_records(
        db_session,
        task.id,
    ) == 0


# ============================
# 5. 数据库约束和事务测试
# ============================

def test_duplicate_attempt_number_rolls_back(
    db_session,
):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    record_in = RepairRecordCreate(
        repair_task_id=task.id,
        attempt_number=1,
        diagnosis="First attempt",
    )

    create_repair_record(
        db_session,
        record_in,
    )

    # 同一个任务不能重复使用第 1 轮
    duplicate_record = RepairRecordCreate(
        repair_task_id=task.id,
        attempt_number=1,
        diagnosis="Duplicate attempt",
    )

    with pytest.raises(IntegrityError):

        create_repair_record(
            db_session,
            duplicate_record,
        )

    # 确认事务回滚后 Session 仍然可以正常使用
    records = get_repair_records(
        db_session,
        task.id,
    )

    assert len(records) == 1
    assert records[0].diagnosis == "First attempt"


def test_create_record_with_missing_task_rolls_back(
    db_session,
):

    record_in = RepairRecordCreate(
        repair_task_id=999999,
        diagnosis="Invalid task record",
    )

    with pytest.raises(IntegrityError):

        create_repair_record(
            db_session,
            record_in,
        )

    # 确认失败后数据库连接仍然可用
    records = db_session.scalars(
        select(RepairRecord)
    ).all()

    assert records == []


def test_delete_task_cascades_to_repair_records(
    db_session,
):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    create_repair_record(
        db_session,
        RepairRecordCreate(
            repair_task_id=task.id,
            diagnosis="Test diagnosis",
        ),
    )

    task_id = task.id

    delete_repair_task(
        db_session,
        task,
    )

    assert get_repair_task(
        db_session,
        task_id,
    ) is None

    assert get_repair_records(
        db_session,
        task_id,
    ) == []
