from types import SimpleNamespace

import pytest
import hashlib
import subprocess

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
    submit_patch_for_review,
    get_pending_review,
    RepositoryNotFoundError,
    RepairTaskNotFoundError,
    RepairRecordNotFoundError,
    InvalidRepairTaskStateError,
    approve_patch_for_application,
    reject_patch_review,
    PatchApplicationError,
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


# ============================
# 9. 人工审核服务测试
# ============================


def test_submit_patch_for_review_success(db_session):
    """成功提交补丁进行人工审核。"""

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    patch_diff = (
        "diff --git a/example.py b/example.py\n"
        "--- a/example.py\n"
        "+++ b/example.py\n"
        "@@ -1 +1 @@\n"
        "-print('old')\n"
        "+print('new')\n"
    )

    task, record = submit_patch_for_review(
        db_session,
        task.id,
        record.id,
        diagnosis="Potential null pointer error",
        patch_diff=patch_diff,
        root_cause="Missing input validation",
    )

    assert task.status == "awaiting_review"
    assert record.patch_diff == patch_diff
    assert record.diagnosis == "Potential null pointer error"
    assert record.root_cause == "Missing input validation"
    assert record.test_status == "not_run"
    assert record.test_command is None


@pytest.mark.parametrize(
    ("diagnosis", "patch_diff"),
    [
        ("", "valid patch"),
        ("Valid diagnosis", ""),
    ],
)
def test_submit_patch_for_review_rejects_empty_content(
    db_session,
    diagnosis,
    patch_diff,
):
    """拒绝空诊断或空补丁。"""

    with pytest.raises(ValueError):

        submit_patch_for_review(
            db_session,
            999999,
            999999,
            diagnosis=diagnosis,
            patch_diff=patch_diff,
        )


def test_submit_patch_for_review_non_running_task(db_session):
    """非运行状态的任务不能提交审核。"""

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    with pytest.raises(InvalidRepairTaskStateError):

        submit_patch_for_review(
            db_session,
            task.id,
            999999,
            diagnosis="Test diagnosis",
            patch_diff="Test patch",
        )


def test_submit_patch_for_review_missing_record(db_session):
    """修复记录不存在时不能提交审核。"""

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

        submit_patch_for_review(
            db_session,
            task.id,
            999999,
            diagnosis="Test diagnosis",
            patch_diff="Test patch",
        )


def test_submit_patch_for_review_wrong_attempt(db_session):
    """不能提交不属于当前轮次的修复记录。"""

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

    with pytest.raises(InvalidRepairTaskStateError):

        submit_patch_for_review(
            db_session,
            task.id,
            wrong_record.id,
            diagnosis="Test diagnosis",
            patch_diff="Test patch",
        )


def test_get_pending_review_success(db_session):
    """成功查询待审核补丁。"""

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    patch_diff = "Test patch content"

    submit_patch_for_review(
        db_session,
        task.id,
        record.id,
        diagnosis="Test diagnosis",
        patch_diff=patch_diff,
    )

    task, record = get_pending_review(
        db_session,
        task.id,
    )

    assert task.status == "awaiting_review"
    assert record.id is not None
    assert record.patch_diff == patch_diff


def test_get_pending_review_non_review_task(db_session):
    """非待审核状态的任务不能查询审核补丁。"""

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    with pytest.raises(InvalidRepairTaskStateError):

        get_pending_review(
            db_session,
            task.id,
        )


def test_get_pending_review_missing_record(db_session):
    """待审核任务缺少对应修复记录时应抛出异常。"""

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task.status = "awaiting_review"
    task.attempt_count = 1

    db_session.commit()

    with pytest.raises(RepairRecordNotFoundError):

        get_pending_review(
            db_session,
            task.id,
        )


def test_get_pending_review_without_patch(db_session):
    """修复记录没有补丁时不能进入审核。"""

    repository = create_test_repository(db_session)

    task = create_test_task(
        db_session,
        repository.id,
    )

    task, record = start_repair_attempt(
        db_session,
        task.id,
    )

    task.status = "awaiting_review"
    record.patch_diff = None

    db_session.commit()

    with pytest.raises(ValueError):

        get_pending_review(
            db_session,
            task.id,
        )


def test_get_pending_review_missing_task(db_session):
    """查询不存在的任务时应抛出异常。"""

    with pytest.raises(RepairTaskNotFoundError):

        get_pending_review(
            db_session,
            999999,
        )

def create_review_ready_task(db, tmp_path):
    """创建一个等待人工审核的修复任务。"""

    repository = create_test_repository(db)

    repository.local_path = str(tmp_path)
    db.commit()

    # 1. 初始化真实 Git 仓库
    def run_git(*args):
        return subprocess.run(
            ["git", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        )

    run_git("init", "-b", "main")

    # 2. 配置测试专用 Git 用户
    run_git("config", "user.name", "CodeFix Test")
    run_git("config", "user.email", "test@codefix.local")

    # 3. 创建初始测试文件
    app_dir = tmp_path / "app"
    app_dir.mkdir(parents=True, exist_ok=True)

    example_file = app_dir / "example.py"
    example_file.write_text(
        'print("old")\n',
        encoding="utf-8",
    )

    # 4. 创建初始提交
    run_git("add", "app/example.py")
    run_git("commit", "-m", "Initial test commit")

    base_commit = run_git(
        "rev-parse",
        "HEAD",
    ).stdout.strip()

    # 5. 创建修复任务
    task = create_test_task(
        db,
        repository.id,
    )

    task.branch_name = "main"
    task.base_commit = base_commit

    db.commit()
    db.refresh(task)

    # 6. 启动修复轮次
    task, record = start_repair_attempt(
        db,
        task.id,
    )

    # 7. 准备测试补丁
    patch_diff = """diff --git a/app/example.py b/app/example.py
index 1111111..2222222 100644
--- a/app/example.py
+++ b/app/example.py
@@ -1 +1 @@
-print("old")
+print("new")
"""

    # 8. 提交人工审核
    task, record = submit_patch_for_review(
        db,
        task.id,
        record.id,
        diagnosis="Example bug diagnosis",
        patch_diff=patch_diff,
    )
    # 9. 保存补丁对应的目标文件和原始源码哈希
    record.target_file = "app/example.py"

    record.source_file_hash = hashlib.sha256(
        example_file.read_bytes()
    ).hexdigest()

    db.commit()
    db.refresh(record)

    return repository, task, record, patch_diff


def test_approve_patch_for_application_success(
    db_session,
    tmp_path,
    monkeypatch,
):
    repository, task, record, patch_diff = (
        create_review_ready_task(
            db_session,
            tmp_path,
        )
    )

    calls = {}

    # 模拟补丁应用成功
    def fake_apply_patch(**kwargs):
        calls.update(kwargs)

        return SimpleNamespace(
            applied=True,
            message="Patch applied successfully",
        )

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        fake_apply_patch,
    )

    # 模拟自动测试通过
    def fake_run_pytest(repository_path):
        calls["test_repository_path"] = str(repository_path)

        return SimpleNamespace(
            passed=True,
            command="python -m pytest -q",
            output="3 passed in 0.12s",
            return_code=0,
            timed_out=False,
        )

    monkeypatch.setattr(
        "app.services.repair_service.run_pytest",
        fake_run_pytest,
    )

    # 执行人工批准
    updated_task, updated_record = (
        approve_patch_for_application(
            db_session,
            task.id,
        )
    )

    # 验证任务状态
    assert updated_task.status == "completed"
    assert updated_task.error_message is None

    # 验证补丁
    assert updated_record.patch_diff == patch_diff
    assert updated_record.error_message is None

    # 验证自动测试结果
    assert updated_record.test_status == "passed"
    assert updated_record.test_command == (
        "python -m pytest -q"
    )
    assert updated_record.test_output == (
        "3 passed in 0.12s"
    )

    # 验证调用参数
    assert calls["repository_path"] == str(tmp_path)
    assert calls["relative_path"] == "app/example.py"
    assert calls["patch_diff"] == patch_diff
    assert calls["test_repository_path"] == str(tmp_path)
    assert updated_record.rollback_status == "not_attempted"
    assert updated_record.rollback_message is None

def test_approve_rejects_modified_source_file(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试补丁生成后源码被修改时拒绝应用。"""

    from app.services.repair_service import (
        PatchApplicationError,
    )

    _, task, _, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    # 模拟人工审核期间源码发生变化
    source_file = tmp_path / "app" / "example.py"

    source_file.write_text(
        'print("modified")\n',
        encoding="utf-8",
    )

    def unexpected_apply(**kwargs):
        pytest.fail("Modified source must not be patched")

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        unexpected_apply,
    )

    with pytest.raises(
        PatchApplicationError,
        match="Source file has changed",
    ):
        approve_patch_for_application(
            db_session,
            task.id,
        )

    db_session.refresh(task)

    assert task.status == "awaiting_review"


def test_approve_rejects_missing_source_hash(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试源码哈希缺失时拒绝应用补丁。"""

    from app.services.repair_service import (
        PatchApplicationError,
    )

    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    # 模拟历史记录缺少源码哈希
    record.source_file_hash = None

    db_session.commit()

    def unexpected_apply(**kwargs):
        pytest.fail("Missing source hash must reject patch")

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        unexpected_apply,
    )

    with pytest.raises(
        PatchApplicationError,
        match="Source file verification failed",
    ):
        approve_patch_for_application(
            db_session,
            task.id,
        )

    db_session.refresh(task)

    assert task.status == "awaiting_review"


def test_approve_rejects_missing_target_file(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试目标源码文件不存在时拒绝应用补丁。"""

    from app.services.repair_service import (
        PatchApplicationError,
    )

    _, task, _, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    # 模拟目标源码文件被删除
    source_file = tmp_path / "app" / "example.py"
    source_file.unlink()

    def unexpected_apply(**kwargs):
        pytest.fail("Missing target file must reject patch")

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        unexpected_apply,
    )

    with pytest.raises(
        PatchApplicationError,
        match="Source file verification failed",
    ):
        approve_patch_for_application(
            db_session,
            task.id,
        )

    db_session.refresh(task)

    assert task.status == "awaiting_review"

def test_approve_patch_application_failure(
    db_session,
    tmp_path,
    monkeypatch,
):
    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    def fake_apply_patch(**kwargs):
        return SimpleNamespace(
            applied=False,
            message="Patch cannot be applied cleanly",
        )

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        fake_apply_patch,
    )

    with pytest.raises(PatchApplicationError):

        approve_patch_for_application(
            db_session,
            task.id,
        )

    db_session.refresh(task)
    db_session.refresh(record)

    assert task.status == "awaiting_review"

    assert task.error_message == (
        "Patch cannot be applied cleanly"
    )

    assert record.error_message == (
        "Patch cannot be applied cleanly"
    )


def test_approve_patch_application_exception(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试补丁应用过程中发生意外异常。"""

    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    def fake_apply_patch(**kwargs):
        raise RuntimeError(
            "simulated patch application error"
        )

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        fake_apply_patch,
    )

    with pytest.raises(PatchApplicationError):
        approve_patch_for_application(
            db_session,
            task.id,
        )

    db_session.refresh(task)
    db_session.refresh(record)

    # 任务不能一直停留在 applying
    assert task.status == "failed"

    # 必须记录应用异常
    assert "simulated patch application error" in (
        task.error_message
    )

    # 测试尚未执行
    assert record.test_status == "not_run"

    # 尚未确认补丁状态，因此不能假装回滚成功
    assert record.rollback_status == "not_attempted"

    # 必须提示人工检查源码
    assert "manual inspection" in (
        record.error_message.lower()
    )



def test_approve_patch_application_timeout_unknown(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试补丁应用结果未知时任务进入失败状态。"""

    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    def fake_apply_patch(**kwargs):
        return SimpleNamespace(
            applied=False,
            outcome_unknown=True,
            message="Patch application timed out",
        )

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        fake_apply_patch,
    )

    with pytest.raises(PatchApplicationError):
        approve_patch_for_application(
            db_session,
            task.id,
        )

    db_session.refresh(task)
    db_session.refresh(record)

    assert task.status == "failed"

    assert record.test_status == "not_run"

    assert record.rollback_status == "not_attempted"

    assert "timed out" in record.error_message.lower()

    assert "manual inspection" in (
        record.error_message.lower()
    )



def test_approve_patch_application_exception_when_persist_fails(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试补丁应用异常后数据库保存失败的处理。"""

    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    def fake_apply_patch(**kwargs):
        raise RuntimeError("original patch error")

    def fake_finish_repair_attempt(**kwargs):
        raise RuntimeError("database persistence error")

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        fake_apply_patch,
    )

    monkeypatch.setattr(
        "app.services.repair_service.finish_repair_attempt",
        fake_finish_repair_attempt,
    )

    with pytest.raises(RuntimeError) as exc_info:
        approve_patch_for_application(
            db_session,
            task.id,
        )

    assert "database persistence error" in str(
        exc_info.value
    )

    # 数据库异常应该保留原始补丁异常作为上下文
    assert isinstance(
        exc_info.value.__context__,
        RuntimeError,
    )

    assert "original patch error" in str(
        exc_info.value.__context__
    )


def test_reject_patch_review_success(
    db_session,
    tmp_path,
):
    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    reason = "补丁修改范围过大，需要重新生成"

    updated_task, updated_record = reject_patch_review(
        db_session,
        task.id,
        reason,
    )

    assert updated_task.status == "rejected"

    assert updated_task.error_message == reason

    assert updated_record.error_message == reason


def test_approve_patch_automatic_rollback_success(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试自动测试失败后成功回滚补丁。"""

    _, task, record, patch_diff = create_review_ready_task(
        db_session,
        tmp_path,
    )

    calls = {}

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        lambda **kwargs: SimpleNamespace(
            applied=True,
            message="Patch applied successfully",
        ),
    )

    def fake_run_pytest(repository_path):
        return SimpleNamespace(
            passed=False,
            command="python -m pytest -q",
            output="2 failed, 5 passed",
            return_code=1,
            timed_out=False,
        )

    monkeypatch.setattr(
        "app.services.repair_service.run_pytest",
        fake_run_pytest,
    )

    def fake_rollback_patch(**kwargs):
        calls.update(kwargs)

        return SimpleNamespace(
            applied=True,
            message="Patch rolled back successfully",
            stderr=None,
        )

    monkeypatch.setattr(
        "app.services.repair_service.rollback_patch",
        fake_rollback_patch,
    )

    updated_task, updated_record = approve_patch_for_application(
        db_session,
        task.id,
    )

    assert updated_task.status == "failed"

    assert updated_record.test_status == "failed"

    # 检查自动回滚状态是否持久化
    assert updated_record.rollback_status == "succeeded"

    assert updated_record.rollback_message is not None

    assert "Automatic rollback succeeded" in (
        updated_record.rollback_message
    )

    assert updated_record.test_output is not None
    assert "2 failed, 5 passed" in updated_record.test_output

    assert "[Automatic Rollback]" in updated_record.test_output
    assert "Automatic rollback succeeded" in updated_record.test_output

    assert "Automated tests failed" in updated_record.error_message
    assert "Automatic rollback succeeded" in updated_record.error_message

    assert calls["relative_path"] == "app/example.py"
    assert calls["patch_diff"] == patch_diff
    assert calls["repository_path"] == str(tmp_path)


def test_approve_patch_automatic_rollback_after_timeout(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试自动测试超时后成功回滚补丁。"""

    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        lambda **kwargs: SimpleNamespace(
            applied=True,
            message="Patch applied successfully",
        ),
    )

    monkeypatch.setattr(
        "app.services.repair_service.run_pytest",
        lambda repository_path: SimpleNamespace(
            passed=False,
            command="python -m pytest -q",
            output="Partial test output",
            return_code=None,
            timed_out=True,
        ),
    )

    rollback_calls = []

    def fake_rollback_patch(**kwargs):
        rollback_calls.append(kwargs)

        return SimpleNamespace(
            applied=True,
            message="Patch rolled back successfully",
            stderr=None,
        )

    monkeypatch.setattr(
        "app.services.repair_service.rollback_patch",
        fake_rollback_patch,
    )

    updated_task, updated_record = approve_patch_for_application(
        db_session,
        task.id,
    )

    assert updated_task.status == "failed"

    assert updated_record.test_status == "timeout"

    assert updated_record.rollback_status == "succeeded"

    assert updated_record.rollback_message is not None

    assert "Automatic rollback succeeded" in (
        updated_record.rollback_message
    )

    assert "Partial test output" in updated_record.test_output

    assert "Automatic rollback succeeded" in updated_record.test_output

    assert "timed out" in updated_record.error_message.lower()

    assert len(rollback_calls) == 1


def test_approve_patch_automatic_rollback_failure(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试自动测试失败且自动回滚失败。"""

    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        lambda **kwargs: SimpleNamespace(
            applied=True,
            message="Patch applied successfully",
        ),
    )

    monkeypatch.setattr(
        "app.services.repair_service.run_pytest",
        lambda repository_path: SimpleNamespace(
            passed=False,
            command="python -m pytest -q",
            output="1 failed",
            return_code=1,
            timed_out=False,
        ),
    )

    def fake_rollback_patch(**kwargs):
        return SimpleNamespace(
            applied=False,
            message="Patch rollback failed",
            stderr="Patch does not apply cleanly",
        )

    monkeypatch.setattr(
        "app.services.repair_service.rollback_patch",
        fake_rollback_patch,
    )

    updated_task, updated_record = approve_patch_for_application(
        db_session,
        task.id,
    )

    assert updated_task.status == "failed"

    assert updated_record.test_status == "failed"

    assert updated_record.rollback_status == "failed"

    assert updated_record.rollback_message is not None

    assert "Automatic rollback failed" in (
        updated_record.rollback_message
    )

    assert "1 failed" in updated_record.test_output

    assert "Automatic rollback failed" in updated_record.test_output

    assert "Manual intervention is required" in updated_record.test_output

    assert "Patch rollback failed" in updated_record.error_message

    assert "Patch does not apply cleanly" in updated_record.error_message


def test_approve_patch_automatic_rollback_exception_marks_unknown(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试自动回滚过程中发生异常。"""

    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        lambda **kwargs: SimpleNamespace(
            applied=True,
            message="Patch applied successfully",
        ),
    )

    monkeypatch.setattr(
        "app.services.repair_service.run_pytest",
        lambda repository_path: SimpleNamespace(
            passed=False,
            command="python -m pytest -q",
            output="1 failed",
            return_code=1,
            timed_out=False,
        ),
    )

    def fake_rollback_patch(**kwargs):
        raise RuntimeError("simulated rollback error")

    monkeypatch.setattr(
        "app.services.repair_service.rollback_patch",
        fake_rollback_patch,
    )

    updated_task, updated_record = approve_patch_for_application(
        db_session,
        task.id,
    )

    assert updated_task.status == "failed"

    assert updated_record.test_status == "failed"

    assert updated_record.rollback_status == "unknown"

    assert "outcome is unknown" in (
        updated_record.rollback_message.lower()
    )

    assert "simulated rollback error" in (
        updated_record.rollback_message
    )

    assert updated_record.rollback_message is not None

    assert "RuntimeError" in updated_record.rollback_message

    assert "Automatic Rollback" in updated_record.test_output

    assert "simulated rollback error" in updated_record.test_output

    assert "RuntimeError" in updated_record.error_message

    assert "Manual inspection is required" in (
        updated_record.error_message
    )

def test_approve_patch_automatic_rollback_timeout_unknown(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试回滚结果未知时正确记录状态。"""

    _, task, record, _ = create_review_ready_task(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        lambda **kwargs: SimpleNamespace(
            applied=True,
            message="Patch applied successfully",
        ),
    )

    monkeypatch.setattr(
        "app.services.repair_service.run_pytest",
        lambda repository_path: SimpleNamespace(
            passed=False,
            command="python -m pytest -q",
            output="1 failed",
            return_code=1,
            timed_out=False,
        ),
    )

    monkeypatch.setattr(
        "app.services.repair_service.rollback_patch",
        lambda **kwargs: SimpleNamespace(
            applied=False,
            outcome_unknown=True,
            message="Rollback timed out",
            stderr=None,
        ),
    )

    updated_task, updated_record = (
        approve_patch_for_application(
            db_session,
            task.id,
        )
    )

    assert updated_task.status == "failed"

    assert updated_record.test_status == "failed"

    assert updated_record.rollback_status == "unknown"

    assert "outcome is unknown" in (
        updated_record.rollback_message.lower()
    )

    assert "manual inspection" in (
        updated_record.rollback_message.lower()
    )

    assert "Rollback timed out" in (
        updated_record.test_output
    )

    assert "Manual inspection is required" in (
        updated_record.error_message
    )

def test_approve_patch_automatic_rollback_after_runner_exception(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试测试执行器发生异常后仍然能够自动回滚。"""

    _, task, _, patch_diff = create_review_ready_task(
        db_session,
        tmp_path,
    )

    # 模拟补丁应用成功
    monkeypatch.setattr(
        "app.services.repair_service.apply_patch",
        lambda **kwargs: SimpleNamespace(
            applied=True,
            message="Patch applied successfully",
        ),
    )

    # 模拟测试执行器抛出异常
    def fake_run_pytest(repository_path):
        raise RuntimeError("simulated test runner error")

    monkeypatch.setattr(
        "app.services.repair_service.run_pytest",
        fake_run_pytest,
    )

    # 记录回滚调用
    rollback_calls = []

    def fake_rollback_patch(**kwargs):
        rollback_calls.append(kwargs)

        return SimpleNamespace(
            applied=True,
            message="Patch rolled back successfully",
            stderr=None,
        )

    monkeypatch.setattr(
        "app.services.repair_service.rollback_patch",
        fake_rollback_patch,
    )

    # 执行人工批准流程
    updated_task, updated_record = approve_patch_for_application(
        db_session,
        task.id,
    )

    # 1. 检查任务状态
    assert updated_task.status == "failed"

    # 2. 检查测试状态
    assert updated_record.test_status == "failed"

    assert updated_record.rollback_status == "succeeded"

    assert updated_record.rollback_message is not None

    assert "Automatic rollback succeeded" in (
        updated_record.rollback_message
    )

    # 3. 检查测试执行异常是否被记录
    assert "runner exception" in updated_record.test_command

    assert "Test runner raised an unexpected exception" in (
        updated_record.test_output
    )

    assert "RuntimeError: simulated test runner error" in (
        updated_record.test_output
    )

    # 4. 检查自动回滚是否成功
    assert "[Automatic Rollback]" in updated_record.test_output

    assert "Automatic rollback succeeded" in (
        updated_record.test_output
    )

    # 5. 检查错误信息
    assert "Automated test execution failed unexpectedly" in (
        updated_record.error_message
    )

    assert "RuntimeError" in updated_record.error_message

    assert "Automatic rollback succeeded" in (
        updated_record.error_message
    )

    # 6. 检查回滚函数确实被调用一次
    assert len(rollback_calls) == 1

    assert rollback_calls[0]["relative_path"] == "app/example.py"

    assert rollback_calls[0]["patch_diff"] == patch_diff

    assert rollback_calls[0]["repository_path"] == str(tmp_path)



def test_approve_patch_automatic_rollback_restores_real_file(
    db_session,
    tmp_path,
):
    """真实验证测试失败后，自动回滚能够恢复源码。"""

    import subprocess

    # 1. 创建待审核修复任务
    # 辅助函数已经完成 Git 仓库初始化和初始文件创建
    _, task, _, patch_diff = create_review_ready_task(
        db_session,
        tmp_path,
    )

    # 2. 获取已经存在的目标源码
    source_file = tmp_path / "app" / "example.py"

    original_source = source_file.read_bytes()

    assert source_file.read_text(
        encoding="utf-8"
    ) == 'print("old")\n'

    # 3. 创建一个故意失败的测试
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(exist_ok=True)

    failure_test = tests_dir / "test_failure.py"

    failure_test.write_bytes(
        b"def test_intentional_failure():\n"
        b'    assert False, "intentional failure"\n'
    )

    # 4. 执行真实修复审批流程
    # 不 Mock apply_patch、run_pytest 和 rollback_patch
    # 保留辅助函数创建的原始 Git Commit
    updated_task, updated_record = approve_patch_for_application(
        db_session,
        task.id,
    )

    # 5. 检查补丁确实被自动回滚
    assert updated_task.status == "failed"
    assert updated_record.test_status == "failed"

    assert updated_record.rollback_status == "succeeded"

    assert updated_record.rollback_message is not None

    assert "Automatic rollback succeeded" in (
        updated_record.rollback_message
    )

    # 6. 检查源码已经恢复
    assert source_file.read_bytes() == original_source

    # 7. 检查测试失败日志
    assert "intentional failure" in updated_record.test_output

    # 8. 检查自动回滚日志
    assert "[Automatic Rollback]" in updated_record.test_output

    assert "Automatic rollback succeeded" in (
        updated_record.test_output
    )

    # 9. 检查 Git 工作区中的目标文件已经恢复
    git_diff = subprocess.run(
        ["git", "diff", "--quiet", "--", "app/example.py"],
        cwd=tmp_path,
        check=False,
    )

    assert git_diff.returncode == 0

def test_approve_patch_database_persistence_failure_after_successful_application(
    db_session,
    tmp_path,
    monkeypatch,
):
    """测试补丁应用和测试通过后，最终数据库保存失败的情况。"""

    # 1. 创建真实 Git 仓库和待审核任务
    _, task, record, patch_diff = create_review_ready_task(
        db_session,
        tmp_path,
    )

    source_file = tmp_path / "app" / "example.py"

    original_source = source_file.read_text(
        encoding="utf-8"
    )

    # 2. 创建一个能够通过的测试
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(exist_ok=True)

    test_file = tests_dir / "test_smoke.py"

    test_file.write_text(
        "def test_smoke():\n"
        "    assert True\n",
        encoding="utf-8",
    )

    # 3. 保存原始数据库提交方法
    original_commit = db_session.commit

    commit_calls = 0

    # 4. 只让最终一次数据库提交失败
    def fail_final_commit():
        nonlocal commit_calls

        commit_calls += 1

        if commit_calls == 2:
            raise RuntimeError(
                "Simulated final persistence failure"
            )

        original_commit()

    monkeypatch.setattr(
        db_session,
        "commit",
        fail_final_commit,
    )


    # 5. 执行真实审批流程
    updated_task, updated_record = (
        approve_patch_for_application(
            db_session,
            task.id,
        )
    )

    # 6. 确认数据库提交次数
    assert commit_calls == 3

    # 7. 检查源码已经自动恢复
    current_source = source_file.read_text(
        encoding="utf-8"
    )

    assert current_source == original_source
    assert current_source == 'print("old")\n'

    # 8. 检查任务最终状态
    assert updated_task.status == "failed"

    # 9. 检查测试结果
    assert updated_record.test_status == "passed"

    assert updated_record.test_command is not None

    # 10. 检查自动回滚结果
    assert updated_record.rollback_status == "succeeded"

    assert "Automatic rollback succeeded" in (
        updated_record.rollback_message
    )

    # 11. 检查异常记录
    assert "Simulated final persistence failure" in (
        updated_record.error_message
    )

    assert "[Persistence Recovery]" in (
        updated_record.test_output
    )

    assert "[Automatic Rollback]" in (
        updated_record.test_output
    )
