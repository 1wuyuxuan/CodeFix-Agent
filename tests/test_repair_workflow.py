
from types import SimpleNamespace

import pytest

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base

# 注册全部数据模型
import app.models

from app.models.repository import Repository

from app.schemas.repair_task import RepairTaskCreate

from app.services.repair_service import (
    create_task,
    start_repair_attempt,
)

from app.services import repair_workflow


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

def create_running_attempt(db, tmp_path):

    repository = Repository(
        name="workflow-test-repository",
        default_branch="main",
    )

    db.add(repository)
    db.commit()
    db.refresh(repository)

    repository.local_path = str(tmp_path)

    db.commit()

    task_in = RepairTaskCreate(
        repository_id=repository.id,
        title="Workflow test",
        description="Fix the add function calculation error",
    )

    task = create_task(
        db,
        task_in,
    )

    task.branch_name = "main"
    task.base_commit = None

    db.commit()

    task, record = start_repair_attempt(
        db,
        task.id,
    )

    return repository, task, record


# ============================
# 3. 正常工作流测试
# ============================

def test_repair_workflow_success(
    db_session,
    tmp_path,
    monkeypatch,
):
    """验证索引、检索、诊断、补丁生成和人工审核流程。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    events = []

    # 1. 模拟 Git 仓库信息
    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "main",
            "current_commit": "test-commit",
        },
    )

    # 2. 模拟增量索引
    def fake_index_repository(**kwargs):

        events.append("index")

        assert kwargs["repository_id"] == repository.id

        return {
            "scanned_count": 5,
            "indexed_count": 2,
            "deleted_file_count": 0,
        }

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        fake_index_repository,
    )

    # 3. 模拟问题检索
    def fake_retrieve(**kwargs):

        events.append("retrieve")

        return {
            "problem_summary": "add 函数计算逻辑错误",
            "retrieval": {},
        }

    monkeypatch.setattr(
        repair_workflow,
        "retrieve_problem_context_with_understanding",
        fake_retrieve,
    )

    # 4. 模拟 Bug 诊断
    def fake_diagnose(**kwargs):

        events.append("diagnose")

        return {
            "diagnosis": {
                "overall_assessment": "发现计算逻辑错误",
                "summary": "add 函数错误使用减法",
                "findings": [
                    {
                        "title": "add 函数计算逻辑错误",
                        "severity": "high",
                        "bug_type": "logic_error",
                        "file": "app/example.py",
                        "line": 2,
                        "description": "加法函数错误使用减法",
                        "evidence": "return a - b",
                        "root_cause": "运算符使用错误",
                        "suggested_fix": "将减法修改为加法",
                        "confidence": 0.99,
                        "repair_eligible": True,
                        "validation_messages": [
                            "代码证据匹配成功",
                        ],
                    }
                ],
            }
        }

    monkeypatch.setattr(
        repair_workflow,
        "diagnose_repository",
        fake_diagnose,
    )

    # 5. 模拟补丁生成
    patch_diff = "mock patch diff"

    def fake_generate_patch(**kwargs):

        events.append("generate")

        return SimpleNamespace(
            patch_diff=patch_diff,
            target_file="app/example.py",
            model="test-model",
            source_file_hash="a" * 64,
        )

    monkeypatch.setattr(
        repair_workflow,
        "generate_patch",
        fake_generate_patch,
    )

    # 6. 模拟补丁验证
    def fake_validate_patch(**kwargs):

        events.append("validate")

        return SimpleNamespace(
            valid=True,
            message="Patch can be applied cleanly",
            stderr=None,
        )

    monkeypatch.setattr(
        repair_workflow,
        "validate_patch",
        fake_validate_patch,
    )

    # 7. 执行完整工作流
    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    # 8. 验证执行顺序
    assert events == [
        "index",
        "retrieve",
        "diagnose",
        "generate",
        "validate",
    ]

    # 9. 验证任务状态
    assert updated_task.status == "awaiting_review"

    # 10. 验证补丁保存
    assert updated_record.patch_diff == patch_diff

    assert updated_record.model_name == "test-model"

    # 11. 验证诊断结果
    assert "add 函数计算逻辑错误" in (
        updated_record.diagnosis
    )

    assert updated_record.error_message is None


# ============================
# 4. 索引失败测试
# ============================

def test_repair_workflow_index_failure(
    db_session,
    tmp_path,
    monkeypatch,
):
    """验证代码索引失败后，工作流正确终止。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "main",
            "current_commit": "test-commit",
        },
    )

    # 模拟索引异常
    def fake_index_repository(**kwargs):

        raise RuntimeError("Simulated indexing failure")

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        fake_index_repository,
    )

    # 索引失败后不应该继续检索
    def unexpected_retrieve(**kwargs):

        pytest.fail(
            "Retrieval should not execute after indexing failure"
        )

    monkeypatch.setattr(
        repair_workflow,
        "retrieve_problem_context_with_understanding",
        unexpected_retrieve,
    )

    # 执行工作流
    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    # 验证任务失败
    assert updated_task.status == "failed"

    # 验证异常信息
    assert "Simulated indexing failure" in (
        updated_task.error_message
    )

    assert "RuntimeError" in (
        updated_record.error_message
    )

    # 验证没有生成补丁
    assert updated_record.patch_diff is None

    # 验证没有执行测试
    assert updated_record.test_status == "not_run"

    # 验证没有执行回滚
    assert updated_record.rollback_status == "not_attempted"


def test_repair_workflow_branch_mismatch(
    db_session,
    tmp_path,
    monkeypatch,
):
    """分支不匹配时，工作流应终止并保存失败状态。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    task.branch_name = "main"
    task.base_commit = "test-commit"
    db_session.commit()

    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "develop",
            "current_commit": "test-commit",
        },
    )

    def unexpected_index(**kwargs):
        pytest.fail("Indexing should not execute")

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        unexpected_index,
    )

    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    assert updated_task.status == "failed"

    assert "Git branch mismatch" in (
        updated_task.error_message
    )

    assert "Git branch mismatch" in (
        updated_record.error_message
    )

    assert updated_record.test_status == "not_run"

    assert updated_record.rollback_status == "not_attempted"

    db_session.refresh(updated_task)
    db_session.refresh(updated_record)

    assert updated_task.status == "failed"
    assert updated_record.patch_diff is None


def test_repair_workflow_commit_mismatch(
    db_session,
    tmp_path,
    monkeypatch,
):
    """Commit 不匹配时，工作流应终止并保存失败状态。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    task.branch_name = "main"
    task.base_commit = "original-commit"
    db_session.commit()

    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "main",
            "current_commit": "new-commit",
        },
    )

    def unexpected_index(**kwargs):
        pytest.fail("Indexing should not execute")

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        unexpected_index,
    )

    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    assert updated_task.status == "failed"

    assert "Git base commit has changed" in (
        updated_task.error_message
    )

    assert "Git base commit has changed" in (
        updated_record.error_message
    )

    assert updated_record.test_status == "not_run"

    assert updated_record.rollback_status == "not_attempted"

    db_session.refresh(updated_task)
    db_session.refresh(updated_record)

    assert updated_task.status == "failed"
    assert updated_record.patch_diff is None


def test_repair_workflow_no_repairable_findings(
    db_session,
    tmp_path,
    monkeypatch,
):
    """没有符合自动修复条件的 Bug 时，保存诊断结果并终止。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "main",
            "current_commit": "test-commit",
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        lambda **kwargs: {
            "scanned_count": 5,
            "indexed_count": 2,
            "deleted_file_count": 0,
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "retrieve_problem_context_with_understanding",
        lambda **kwargs: {
            "problem_summary": "检查代码中的潜在问题",
            "retrieval": {},
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "diagnose_repository",
        lambda **kwargs: {
            "diagnosis": {
                "overall_assessment": "发现一个潜在问题",
                "summary": "该问题需要人工进一步确认",
                "findings": [
                    {
                        "title": "潜在逻辑问题",
                        "severity": "medium",
                        "bug_type": "logic_error",
                        "file": "app/example.py",
                        "line": 2,
                        "description": "可能存在逻辑问题",
                        "evidence": "return a - b",
                        "root_cause": "尚不能确定",
                        "suggested_fix": "需要人工检查",
                        "confidence": 0.65,
                        "repair_eligible": False,
                        "validation_messages": [
                            "证据不足，暂不建议自动修复",
                        ],
                        "validation_status": "uncertain",
                    }
                ],
            }
        },
    )

    def unexpected_generate(**kwargs):
        pytest.fail(
            "Patch generation should not execute "
            "without repair-eligible findings"
        )

    def unexpected_validate(**kwargs):
        pytest.fail("Patch validation should not execute")

    def unexpected_review(**kwargs):
        pytest.fail("Patch review should not be submitted")

    monkeypatch.setattr(
        repair_workflow,
        "generate_patch",
        unexpected_generate,
    )

    monkeypatch.setattr(
        repair_workflow,
        "validate_patch",
        unexpected_validate,
    )

    monkeypatch.setattr(
        repair_workflow,
        "submit_patch_for_review",
        unexpected_review,
    )

    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    assert updated_task.status == "failed"

    assert "No repair-eligible findings found" in (
        updated_task.error_message
    )

    assert "潜在逻辑问题" in updated_record.diagnosis

    assert updated_record.patch_diff is None

    assert updated_record.test_status == "not_run"

    assert updated_record.rollback_status == "not_attempted"

    db_session.refresh(updated_task)
    db_session.refresh(updated_record)

    assert updated_task.status == "failed"
    assert "潜在逻辑问题" in updated_record.diagnosis


def test_repair_workflow_retrieval_failure(
    db_session,
    tmp_path,
    monkeypatch,
):
    """问题检索失败时，工作流应正确保存失败状态。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "main",
            "current_commit": "test-commit",
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        lambda **kwargs: {
            "scanned_count": 5,
            "indexed_count": 2,
            "deleted_file_count": 0,
        },
    )

    def fake_retrieve(**kwargs):
        raise RuntimeError("Simulated retrieval failure")

    monkeypatch.setattr(
        repair_workflow,
        "retrieve_problem_context_with_understanding",
        fake_retrieve,
    )

    def unexpected_diagnose(**kwargs):
        pytest.fail("Diagnosis should not execute after retrieval failure")

    def unexpected_generate(**kwargs):
        pytest.fail("Patch generation should not execute")

    monkeypatch.setattr(
        repair_workflow,
        "diagnose_repository",
        unexpected_diagnose,
    )

    monkeypatch.setattr(
        repair_workflow,
        "generate_patch",
        unexpected_generate,
    )

    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    assert updated_task.status == "failed"

    assert "Simulated retrieval failure" in (
        updated_task.error_message
    )

    assert "RuntimeError" in updated_record.error_message

    assert updated_record.patch_diff is None

    assert updated_record.test_status == "not_run"

    assert updated_record.rollback_status == "not_attempted"

    db_session.refresh(updated_task)
    db_session.refresh(updated_record)

    assert updated_task.status == "failed"
    assert updated_record.patch_diff is None


def test_repair_workflow_diagnosis_failure(
    db_session,
    tmp_path,
    monkeypatch,
):
    """Bug 诊断失败时，工作流应正确保存失败状态。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "main",
            "current_commit": "test-commit",
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        lambda **kwargs: {
            "scanned_count": 5,
            "indexed_count": 2,
            "deleted_file_count": 0,
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "retrieve_problem_context_with_understanding",
        lambda **kwargs: {
            "problem_summary": "add 函数计算逻辑错误",
            "retrieval": {},
        },
    )

    def fake_diagnose(**kwargs):
        raise RuntimeError("Simulated diagnosis failure")

    monkeypatch.setattr(
        repair_workflow,
        "diagnose_repository",
        fake_diagnose,
    )

    def unexpected_generate(**kwargs):
        pytest.fail("Patch generation should not execute")

    def unexpected_review(**kwargs):
        pytest.fail("Patch review should not be submitted")

    monkeypatch.setattr(
        repair_workflow,
        "generate_patch",
        unexpected_generate,
    )

    monkeypatch.setattr(
        repair_workflow,
        "submit_patch_for_review",
        unexpected_review,
    )

    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    assert updated_task.status == "failed"

    assert "Simulated diagnosis failure" in (
        updated_task.error_message
    )

    assert "RuntimeError" in updated_record.error_message

    assert updated_record.patch_diff is None

    assert updated_record.test_status == "not_run"

    assert updated_record.rollback_status == "not_attempted"

    db_session.refresh(updated_task)
    db_session.refresh(updated_record)

    assert updated_task.status == "failed"
    assert updated_record.patch_diff is None


def test_repair_workflow_generation_failure(
    db_session,
    tmp_path,
    monkeypatch,
):
    """补丁生成失败时，工作流应正确保存失败状态。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "main",
            "current_commit": "test-commit",
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        lambda **kwargs: {
            "scanned_count": 5,
            "indexed_count": 2,
            "deleted_file_count": 0,
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "retrieve_problem_context_with_understanding",
        lambda **kwargs: {
            "problem_summary": "add 函数计算逻辑错误",
            "retrieval": {},
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "diagnose_repository",
        lambda **kwargs: {
            "diagnosis": {
                "overall_assessment": "发现计算逻辑错误",
                "summary": "add 函数错误使用减法",
                "findings": [
                    {
                        "title": "add 函数计算错误",
                        "severity": "high",
                        "bug_type": "logic_error",
                        "file": "app/example.py",
                        "line": 2,
                        "description": "加法函数错误使用减法",
                        "evidence": "return a - b",
                        "root_cause": "运算符使用错误",
                        "suggested_fix": "将减法修改为加法",
                        "confidence": 0.99,
                        "repair_eligible": True,
                        "validation_messages": [
                            "代码证据匹配成功",
                        ],
                    }
                ],
            }
        },
    )

    def fake_generate(**kwargs):
        raise RuntimeError("Simulated patch generation failure")

    def unexpected_validate(**kwargs):
        pytest.fail("Patch validation should not execute")

    def unexpected_review(**kwargs):
        pytest.fail("Patch review should not be submitted")

    monkeypatch.setattr(
        repair_workflow,
        "generate_patch",
        fake_generate,
    )

    monkeypatch.setattr(
        repair_workflow,
        "validate_patch",
        unexpected_validate,
    )

    monkeypatch.setattr(
        repair_workflow,
        "submit_patch_for_review",
        unexpected_review,
    )

    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    assert updated_task.status == "failed"

    assert "Simulated patch generation failure" in (
        updated_task.error_message
    )

    assert "RuntimeError" in updated_record.error_message

    assert "add 函数计算错误" in updated_record.diagnosis

    assert updated_record.patch_diff is None

    assert updated_record.test_status == "not_run"

    assert updated_record.rollback_status == "not_attempted"

    db_session.refresh(updated_task)
    db_session.refresh(updated_record)

    assert updated_task.status == "failed"
    assert updated_record.patch_diff is None


def test_repair_workflow_validation_failure(
    db_session,
    tmp_path,
    monkeypatch,
):
    """补丁验证失败时，不应提交人工审核。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "main",
            "current_commit": "test-commit",
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        lambda **kwargs: {
            "scanned_count": 5,
            "indexed_count": 2,
            "deleted_file_count": 0,
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "retrieve_problem_context_with_understanding",
        lambda **kwargs: {
            "problem_summary": "add 函数计算逻辑错误",
            "retrieval": {},
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "diagnose_repository",
        lambda **kwargs: {
            "diagnosis": {
                "overall_assessment": "发现计算逻辑错误",
                "summary": "add 函数错误使用减法",
                "findings": [
                    {
                        "title": "add 函数计算错误",
                        "severity": "high",
                        "bug_type": "logic_error",
                        "file": "app/example.py",
                        "line": 2,
                        "description": "加法函数错误使用减法",
                        "evidence": "return a - b",
                        "root_cause": "运算符使用错误",
                        "suggested_fix": "将减法修改为加法",
                        "confidence": 0.99,
                        "repair_eligible": True,
                        "validation_messages": [
                            "代码证据匹配成功",
                        ],
                    }
                ],
            }
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "generate_patch",
        lambda **kwargs: SimpleNamespace(
            patch_diff="mock patch diff",
            target_file="app/example.py",
            model="test-model",
            source_file_hash="a" * 64,
        ),
    )

    monkeypatch.setattr(
        repair_workflow,
        "validate_patch",
        lambda **kwargs: SimpleNamespace(
            valid=False,
            message="Patch context mismatch",
            stderr="Invalid patch context",
        ),
    )

    def unexpected_review(**kwargs):
        pytest.fail(
            "Patch review should not be submitted "
            "when validation fails"
        )

    monkeypatch.setattr(
        repair_workflow,
        "submit_patch_for_review",
        unexpected_review,
    )

    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    assert updated_task.status == "failed"

    assert "Patch validation failed" in (
        updated_task.error_message
    )

    assert "Patch context mismatch" in (
        updated_task.error_message
    )

    assert "Invalid patch context" in (
        updated_task.error_message
    )

    assert updated_record.patch_diff == "mock patch diff"

    assert "add 函数计算错误" in updated_record.diagnosis

    assert updated_record.test_status == "not_run"

    assert updated_record.rollback_status == "not_attempted"

    db_session.refresh(updated_task)
    db_session.refresh(updated_record)

    assert updated_task.status == "failed"
    assert updated_record.patch_diff == "mock patch diff"


def test_repair_workflow_invalid_diagnosis_structure(
    db_session,
    tmp_path,
    monkeypatch,
):
    """诊断结果结构异常时，工作流应正确保存失败状态。"""

    repository, task, record = create_running_attempt(
        db_session,
        tmp_path,
    )

    monkeypatch.setattr(
        repair_workflow,
        "get_repository_info",
        lambda path: {
            "branch": "main",
            "current_commit": "test-commit",
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "index_repository",
        lambda **kwargs: {
            "scanned_count": 5,
            "indexed_count": 2,
            "deleted_file_count": 0,
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "retrieve_problem_context_with_understanding",
        lambda **kwargs: {
            "problem_summary": "add 函数计算逻辑错误",
            "retrieval": {},
        },
    )

    monkeypatch.setattr(
        repair_workflow,
        "diagnose_repository",
        lambda **kwargs: {
            "diagnosis": {
                "overall_assessment": "诊断结果异常",
                "summary": "findings 字段格式错误",
                "findings": "invalid findings structure",
            }
        },
    )

    def unexpected_generate(**kwargs):
        pytest.fail("Patch generation should not execute")

    def unexpected_review(**kwargs):
        pytest.fail("Patch review should not be submitted")

    monkeypatch.setattr(
        repair_workflow,
        "generate_patch",
        unexpected_generate,
    )

    monkeypatch.setattr(
        repair_workflow,
        "submit_patch_for_review",
        unexpected_review,
    )

    updated_task, updated_record = (
        repair_workflow.run_repair_workflow(
            db=db_session,
            task=task,
            record=record,
        )
    )

    assert updated_task.status == "failed"

    assert updated_record.patch_diff is None

    assert updated_record.test_status == "not_run"

    assert updated_record.rollback_status == "not_attempted"

    assert updated_record.error_message is not None

    db_session.refresh(updated_task)
    db_session.refresh(updated_record)

    assert updated_task.status == "failed"
    assert updated_record.patch_diff is None
