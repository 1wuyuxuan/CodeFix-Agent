from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.db.session import get_db

import app.api.routes.repair_tasks as repair_tasks_route


@pytest.fixture
def client():
    """创建 HTTP 测试客户端，并覆盖数据库依赖。"""

    original_overrides = app.dependency_overrides.copy()

    def override_get_db():
        yield None

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    app.dependency_overrides.update(original_overrides)


def make_payload():
    """构造合法的修复结果请求。"""

    return {
        "repair_record_id": 1,
        "diagnosis": "Repair attempt failed",
        "root_cause": "Mock root cause",
        "patch_diff": None,
        "test_command": "pytest",
        "test_output": "Tests failed",
        "test_status": "failed",
        "task_status": "failed",
        "error_message": "Regression tests failed",
    }


def test_http_finish_rejects_passed_test_status(
    client,
    monkeypatch,
):
    """测试客户端不能伪造测试通过状态。"""

    def unexpected_finish(**kwargs):
        pytest.fail(
            "Invalid request should not reach service layer"
        )

    monkeypatch.setattr(
        repair_tasks_route,
        "finish_repair_attempt",
        unexpected_finish,
    )

    payload = make_payload()
    payload["test_status"] = "passed"

    response = client.post(
        "/api/v1/repair-tasks/1/finish",
        json=payload,
    )

    assert response.status_code == 422


def test_http_finish_rejects_completed_task_status(
    client,
    monkeypatch,
):
    """测试客户端不能直接将任务标记为完成。"""

    def unexpected_finish(**kwargs):
        pytest.fail(
            "Invalid request should not reach service layer"
        )

    monkeypatch.setattr(
        repair_tasks_route,
        "finish_repair_attempt",
        unexpected_finish,
    )

    payload = make_payload()
    payload["test_status"] = "failed"
    payload["task_status"] = "completed"

    response = client.post(
        "/api/v1/repair-tasks/1/finish",
        json=payload,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "test_status",
    [
        "not_run",
        "failed",
        "timeout",
    ],
)
def test_http_finish_accepts_valid_test_status(
    client,
    monkeypatch,
    test_status,
):
    """测试合法的测试状态能够进入业务服务层。"""

    captured = {}

    def fake_finish(**kwargs):
        captured.update(kwargs)

        raise repair_tasks_route.InvalidRepairTaskStateError(
            "Mock service reached"
        )

    monkeypatch.setattr(
        repair_tasks_route,
        "finish_repair_attempt",
        fake_finish,
    )

    payload = make_payload()
    payload["test_status"] = test_status

    response = client.post(
        "/api/v1/repair-tasks/1/finish",
        json=payload,
    )

    # 服务层被成功调用，随后模拟业务状态冲突
    assert response.status_code == 409

    assert captured["test_status"] == test_status
    assert captured["task_status"] == "failed"
    assert captured["repair_task_id"] == 1


def test_http_finish_uses_safe_default_status(
    client,
    monkeypatch,
):
    """测试未提供状态时使用安全默认值。"""

    captured = {}

    def fake_finish(**kwargs):
        captured.update(kwargs)

        raise repair_tasks_route.InvalidRepairTaskStateError(
            "Mock service reached"
        )

    monkeypatch.setattr(
        repair_tasks_route,
        "finish_repair_attempt",
        fake_finish,
    )

    payload = {
        "repair_record_id": 1,
        "diagnosis": "Repair attempt failed",
    }

    response = client.post(
        "/api/v1/repair-tasks/1/finish",
        json=payload,
    )

    assert response.status_code == 409

    assert captured["test_status"] == "not_run"
    assert captured["task_status"] == "failed"


def test_http_finish_rejects_invalid_test_status(
    client,
):
    """测试不在允许范围内的测试状态。"""

    payload = make_payload()
    payload["test_status"] = "success"

    response = client.post(
        "/api/v1/repair-tasks/1/finish",
        json=payload,
    )

    assert response.status_code == 422

def test_http_approve_patch_application_error(
    client,
    monkeypatch,
):
    """测试补丁应用失败时返回 HTTP 422。"""

    def fake_approve(db, repair_task_id):
        assert repair_task_id == 1

        raise repair_tasks_route.PatchApplicationError(
            "Patch cannot be applied cleanly"
        )

    monkeypatch.setattr(
        repair_tasks_route,
        "approve_patch_for_application",
        fake_approve,
    )

    response = client.post(
        "/api/v1/repair-tasks/1/approve"
    )

    assert response.status_code == 422

    assert response.json()["detail"] == (
        "Patch cannot be applied cleanly"
    )


def test_http_read_repair_records_returns_unknown_rollback_status(
    client,
    monkeypatch,
):
    """测试查询修复历史时能够正确返回未知回滚状态。"""

    record = SimpleNamespace(
        id=9,
        repair_task_id=1,
        attempt_number=1,
        llm_provider=None,
        model_name="deepseek-flash",
        diagnosis="Bug diagnosis completed",
        root_cause="Simulated rollback exception",
        patch_diff="diff --git a/example.py b/example.py",
        test_command="python -m pytest -q",
        test_output="1 failed",
        test_status="failed",
        rollback_status="unknown",
        rollback_message=(
            "Automatic rollback raised an unexpected exception. "
            "The rollback outcome is unknown."
        ),
        error_message=(
            "Manual inspection is required."
        ),
        created_at=datetime(
            2026, 11, 25, 11, 0,
            tzinfo=timezone.utc,
        ),
    )

    captured = {}

    def fake_list_records(db, repair_task_id):
        captured["db"] = db
        captured["repair_task_id"] = repair_task_id

        return [record]

    monkeypatch.setattr(
        repair_tasks_route,
        "list_repair_records",
        fake_list_records,
    )

    response = client.get(
        "/api/v1/repair-tasks/1/records"
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 1

    assert data[0]["id"] == 9
    assert data[0]["repair_task_id"] == 1

    assert data[0]["test_status"] == "failed"
    assert data[0]["rollback_status"] == "unknown"

    assert "outcome is unknown" in (
        data[0]["rollback_message"].lower()
    )

    assert "Manual inspection is required" in (
        data[0]["error_message"]
    )

    assert captured["db"] is None
    assert captured["repair_task_id"] == 1


def test_http_read_repair_records_returns_404_for_missing_task(
    client,
    monkeypatch,
):
    """测试查询不存在的修复任务时返回 HTTP 404。"""

    def fake_list_records(db, repair_task_id):
        raise repair_tasks_route.RepairTaskNotFoundError(
            f"Repair task {repair_task_id} not found"
        )

    monkeypatch.setattr(
        repair_tasks_route,
        "list_repair_records",
        fake_list_records,
    )

    response = client.get(
        "/api/v1/repair-tasks/999/records"
    )

    assert response.status_code == 404

    assert response.json()["detail"] == (
        "Repair task 999 not found"
    )


def test_http_approve_patch_success(
    client,
    monkeypatch,
):
    """测试正常批准补丁后返回完整修复结果。"""

    now = datetime(
        2026, 11, 25, 12, 0,
        tzinfo=timezone.utc,
    )

    # 模拟正常完成的修复任务
    task = SimpleNamespace(
        id=1,
        repository_id=1,
        title="Fix calculation error",
        description="Fix the add function",
        status="completed",
        priority="medium",
        branch_name="main",
        base_commit="test-commit",
        attempt_count=1,
        error_message=None,
        created_at=now,
        updated_at=now,
        started_at=now,
        completed_at=now,
    )

    # 模拟本轮修复记录
    record = SimpleNamespace(
        id=1,
        repair_task_id=1,
        attempt_number=1,
        llm_provider="deepseek",
        model_name="deepseek-flash",
        diagnosis="发现计算逻辑错误",
        root_cause="加法函数错误使用减法",
        patch_diff="mock patch diff",
        test_command="python -m pytest -q",
        test_output="377 passed",
        test_status="passed",
        rollback_status="not_attempted",
        rollback_message=None,
        error_message=None,
        created_at=now,
    )

    captured = {}

    def fake_approve(db, repair_task_id):
        captured["repair_task_id"] = repair_task_id

        return task, record

    monkeypatch.setattr(
        repair_tasks_route,
        "approve_patch_for_application",
        fake_approve,
    )

    # 调用人工批准接口
    response = client.post(
        "/api/v1/repair-tasks/1/approve"
    )

    # 验证 HTTP 状态码
    assert response.status_code == 200

    data = response.json()

    # 验证任务信息
    assert data["task"]["id"] == 1
    assert data["task"]["status"] == "completed"

    # 验证修复记录
    assert data["record"]["id"] == 1
    assert data["record"]["attempt_number"] == 1

    # 验证补丁信息
    assert data["record"]["patch_diff"] == "mock patch diff"

    # 验证测试结果
    assert data["record"]["test_status"] == "passed"
    assert data["record"]["test_command"] == (
        "python -m pytest -q"
    )
    assert data["record"]["test_output"] == "377 passed"

    # 验证回滚信息
    assert data["record"]["rollback_status"] == (
        "not_attempted"
    )
    assert data["record"]["rollback_message"] is None

    # 验证接口正确传递任务 ID
    assert captured["repair_task_id"] == 1
