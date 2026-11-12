
import pytest

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base

# 注册全部数据模型
import app.models

from app.models.repository import Repository
from app.models.repair_task import RepairTask
from app.models.repair_record import RepairRecord

from app.schemas.repair_task import (
    RepairTaskCreate,
    RepairTaskUpdate,
)

from app.services.repair_service import (
    create_task,
    get_task,
    list_tasks,
    update_task,
    delete_task,
    start_repair_attempt,
    finish_repair_attempt,
    list_repair_records,
    RepositoryNotFoundError,
    RepairTaskNotFoundError,
    RepairRecordNotFoundError,
    InvalidRepairTaskStateError,
)


# ============================
# 1. 测试数据库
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

def create_test_repository(db):

    repository = Repository(
        name="test-repository",
        default_branch="main",
    )

    db.add(repository)
    db.commit()
    db.refresh(repository)

    return repository


def create_test_task(db, repository_id):

    task_in = RepairTaskCreate(
        repository_id=repository_id,
        title="Test repair task",
        description="Test bug description",
    )

    return create_task(db, task_in)


# ============================
# 3. 创建与查询测试
# ============================

def test_create_task_success(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    assert task.id is not None
    assert task.repository_id == repository.id
    assert task.status == "pending"
    assert task.attempt_count == 0


def test_create_task_missing_repository(db_session):

    task_in = RepairTaskCreate(
        repository_id=999999,
        title="Invalid task",
        description="Repository does not exist",
    )

    with pytest.raises(RepositoryNotFoundError):

        create_task(db_session, task_in)

    assert db_session.scalars(
        select(RepairTask)
    ).all() == []


def test_get_task_missing(db_session):

    with pytest.raises(RepairTaskNotFoundError):

        get_task(db_session, 999999)


def test_list_tasks_filters_and_pagination(db_session):

    repository_a = create_test_repository(db_session)
    repository_b = create_test_repository(db_session)

    task_a1 = create_test_task(
        db_session,
        repository_a.id,
    )

    task_a2 = create_test_task(
        db_session,
        repository_a.id,
    )

    task_b = create_test_task(
        db_session,
        repository_b.id,
    )

    task_a1.status = "completed"
    db_session.commit()

    # 按仓库筛选
    result = list_tasks(
        db_session,
        repository_id=repository_a.id,
    )

    assert len(result) == 2
    assert all(
        item.repository_id == repository_a.id
        for item in result
    )

    # 按状态筛选
    result = list_tasks(
        db_session,
        status="completed",
    )

    assert len(result) == 1
    assert result[0].id == task_a1.id

    # 分页
    page_1 = list_tasks(
        db_session,
        repository_id=repository_a.id,
        skip=0,
        limit=1,
    )

    page_2 = list_tasks(
        db_session,
        repository_id=repository_a.id,
        skip=1,
        limit=1,
    )

    assert len(page_1) == 1
    assert len(page_2) == 1
    assert page_1[0].id != page_2[0].id

    assert task_b.id != task_a1.id


@pytest.mark.parametrize(
    ("skip", "limit"),
    [
        (-1, 20),
        (0, 0),
        (0, 101),
    ],
)
def test_list_tasks_invalid_pagination(
    db_session,
    skip,
    limit,
):

    with pytest.raises(ValueError):

        list_tasks(
            db_session,
            skip=skip,
            limit=limit,
        )


# ============================
# 4. 更新与删除测试
# ============================

def test_update_task(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    updated = update_task(
        db_session,
        task.id,
        RepairTaskUpdate(
            title="Updated task",
            priority="high",
        ),
    )

    assert updated.title == "Updated task"
    assert updated.priority == "high"

    # 空更新不应修改原数据
    unchanged = update_task(
        db_session,
        task.id,
        RepairTaskUpdate(),
    )

    assert unchanged.title == "Updated task"
    assert unchanged.priority == "high"


def test_delete_task_cascades_to_records(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    task_id = task.id

    delete_task(
        db_session,
        task_id,
    )

    assert db_session.get(
        RepairTask,
        task_id,
    ) is None

    records = db_session.scalars(
        select(RepairRecord).where(
            RepairRecord.repair_task_id == task_id
        )
    ).all()

    assert records == []


# ============================
# 5. 启动修复测试
# ============================

def test_start_repair_attempt(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    updated_task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    assert updated_task.status == "running"
    assert updated_task.attempt_count == 1
    assert updated_task.started_at is not None
    assert updated_task.completed_at is None

    assert record.id is not None
    assert record.repair_task_id == task.id
    assert record.attempt_number == 1
    assert record.test_status == "not_run"


def test_start_repair_attempt_rejects_running_task(
    db_session,
):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    start_repair_attempt(
        db_session,
        task.id,
    )

    with pytest.raises(InvalidRepairTaskStateError):

        start_repair_attempt(
            db_session,
            task.id,
        )

    records = list_repair_records(
        db_session,
        task.id,
    )

    assert len(records) == 1

    assert get_task(
        db_session,
        task.id,
    ).attempt_count == 1


# ============================
# 6. 失败重试测试
# ============================

def test_retry_after_failure(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    # 第一次修复
    task, record_1 = start_repair_attempt(
        db_session,
        task.id,
    )

    finish_repair_attempt(
        db_session,
        task.id,
        record_1.id,
        diagnosis="First repair failed",
        test_status="failed",
        task_status="failed",
        error_message="Test execution failed",
    )

    # 第二次修复
    task, record_2 = start_repair_attempt(
        db_session,
        task.id,
    )

    assert task.status == "running"
    assert task.attempt_count == 2

    assert record_2.attempt_number == 2
    assert record_1.id != record_2.id

    # 历史记录应当保留
    records = list_repair_records(
        db_session,
        task.id,
    )

    assert len(records) == 2

    assert [
        record.attempt_number
        for record in records
    ] == [1, 2]


# ============================
# 7. 完成修复测试
# ============================

def test_finish_repair_attempt_success(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    updated_task, updated_record = finish_repair_attempt(
        db_session,
        task.id,
        record.id,
        diagnosis="Found and fixed a null pointer bug",
        root_cause="Missing null check",
        patch_diff="--- old.py\n+++ new.py",
        test_command="pytest",
        test_output="All tests passed",
        test_status="passed",
        task_status="completed",
    )

    assert updated_task.status == "completed"
    assert updated_task.completed_at is not None
    assert updated_task.error_message is None

    assert updated_record.diagnosis == (
        "Found and fixed a null pointer bug"
    )

    assert updated_record.root_cause == "Missing null check"
    assert updated_record.test_status == "passed"
    assert updated_record.test_output == "All tests passed"
    assert updated_record.patch_diff is not None


def test_finish_repair_attempt_failure(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    updated_task, updated_record = finish_repair_attempt(
        db_session,
        task.id,
        record.id,
        diagnosis="Repair attempt failed",
        test_status="failed",
        task_status="failed",
        error_message="Regression tests failed",
    )

    assert updated_task.status == "failed"
    assert updated_task.completed_at is not None
    assert updated_task.error_message == "Regression tests failed"

    assert updated_record.test_status == "failed"
    assert updated_record.error_message == "Regression tests failed"


# ============================
# 8. 修复结果校验测试
# ============================

def test_finish_repair_attempt_empty_diagnosis(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    with pytest.raises(ValueError):

        finish_repair_attempt(
            db_session,
            task.id,
            record.id,
            diagnosis="   ",
        )

    assert get_task(
        db_session,
        task.id,
    ).status == "running"


def test_failed_test_cannot_complete_task(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    with pytest.raises(ValueError):

        finish_repair_attempt(
            db_session,
            task.id,
            record.id,
            diagnosis="Repair completed",
            test_status="failed",
            task_status="completed",
        )

    assert get_task(
        db_session,
        task.id,
    ).status == "running"


def test_finish_repair_attempt_non_running_task(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    with pytest.raises(InvalidRepairTaskStateError):

        finish_repair_attempt(
            db_session,
            task.id,
            999999,
            diagnosis="Test diagnosis",
        )


def test_finish_repair_attempt_missing_record(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    start_repair_attempt(
        db_session,
        task.id,
    )

    with pytest.raises(RepairRecordNotFoundError):

        finish_repair_attempt(
            db_session,
            task.id,
            999999,
            diagnosis="Test diagnosis",
        )


def test_finish_repair_attempt_wrong_attempt(db_session):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    wrong_record = RepairRecord(
        repair_task_id=task.id,
        attempt_number=99,
        diagnosis="Wrong attempt",
    )

    db_session.add(wrong_record)
    db_session.commit()
    db_session.refresh(wrong_record)

    with pytest.raises(InvalidRepairTaskStateError):

        finish_repair_attempt(
            db_session,
            task.id,
            wrong_record.id,
            diagnosis="Test diagnosis",
        )


# ============================
# 9. 事务回滚测试
# ============================

def test_start_attempt_transaction_rollback(
    db_session,
    monkeypatch,
):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    original_commit = db_session.commit

    def fail_commit():
        raise RuntimeError("Simulated database failure")

    monkeypatch.setattr(
        db_session,
        "commit",
        fail_commit,
    )

    with pytest.raises(RuntimeError):

        start_repair_attempt(
            db_session,
            task.id,
        )

    monkeypatch.setattr(
        db_session,
        "commit",
        original_commit,
    )

    db_session.expire_all()

    refreshed_task = db_session.get(
        RepairTask,
        task.id,
    )

    assert refreshed_task.status == "pending"
    assert refreshed_task.attempt_count == 0

    records = db_session.scalars(
        select(RepairRecord)
    ).all()

    assert records == []


def test_finish_attempt_transaction_rollback(
    db_session,
    monkeypatch,
):

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    original_commit = db_session.commit

    def fail_commit():
        raise RuntimeError("Simulated database failure")

    monkeypatch.setattr(
        db_session,
        "commit",
        fail_commit,
    )

    with pytest.raises(RuntimeError):

        finish_repair_attempt(
            db_session,
            task.id,
            record.id,
            diagnosis="Updated diagnosis",
            test_status="passed",
            task_status="completed",
        )

    monkeypatch.setattr(
        db_session,
        "commit",
        original_commit,
    )

    db_session.expire_all()

    refreshed_task = db_session.get(
        RepairTask,
        task.id,
    )

    refreshed_record = db_session.get(
        RepairRecord,
        record.id,
    )

    assert refreshed_task.status == "running"

    assert refreshed_record.diagnosis == (
        "Repair attempt started; diagnosis pending."
    )

    assert refreshed_record.test_status == "not_run"
