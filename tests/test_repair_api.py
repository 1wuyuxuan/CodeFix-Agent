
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