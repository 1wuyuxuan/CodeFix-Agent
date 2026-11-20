
from types import SimpleNamespace

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.db.session import get_db

import app.api.routes.diagnosis as diagnosis_route

from app.services.llm_client import LLMClientError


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


def setup_repository(monkeypatch, local_path):
    """模拟数据库中的仓库记录。"""

    repository = SimpleNamespace(
        local_path=local_path
    )

    monkeypatch.setattr(
        diagnosis_route.repository_crud,
        "get_repository",
        lambda db, repository_id: repository,
    )

    return repository


def make_payload():
    return {
        "problem_description": "登录时 token 校验失败"
    }


def test_http_problem_diagnosis_success(
    client,
    monkeypatch,
    tmp_path,
):
    """测试 HTTP 请求成功完成问题驱动诊断。"""

    setup_repository(
        monkeypatch,
        str(tmp_path),
    )

    problem_context = {
        "problem_description": "登录时 token 校验失败",
        "problem_summary": "登录验证异常",
        "search_terms": ["token", "login"],
        "retrieval": {
            "matched_files": [
                {"file": "app/auth.py"}
            ],
            "candidate_functions": [
                {"name": "login_user"}
            ],
            "related_functions": [],
            "retrieval_summary": {
                "matched_file_count": 1
            }
        },
        "pipeline_summary": {
            "matched_file_count": 1
        }
    }

    monkeypatch.setattr(
        diagnosis_route,
        "retrieve_problem_context_with_understanding",
        lambda **kwargs: problem_context,
    )

    monkeypatch.setattr(
        diagnosis_route,
        "diagnose_repository",
        lambda **kwargs: {
            "diagnosis": {
                "findings": []
            }
        },
    )

    response = client.post(
        "/api/v1/repositories/1/diagnose/problem",
        json=make_payload(),
    )

    assert response.status_code == 200

    data = response.json()

    assert "diagnosis" in data
    assert "problem_context" in data

    assert (
        data["problem_context"]["problem_summary"]
        == "登录验证异常"
    )

    assert data["problem_context"]["search_terms"] == [
        "token",
        "login"
    ]

    assert (
        data["problem_context"]["retrieval"]["matched_files"][0]["file"]
        == "app/auth.py"
    )


def test_http_repository_not_found(
    client,
    monkeypatch,
):
    """测试仓库不存在时返回 404。"""

    monkeypatch.setattr(
        diagnosis_route.repository_crud,
        "get_repository",
        lambda db, repository_id: None,
    )

    response = client.post(
        "/api/v1/repositories/999/diagnose/problem",
        json=make_payload(),
    )

    assert response.status_code == 404


def test_http_missing_repository_path(
    client,
    monkeypatch,
):
    """测试仓库没有本地路径时返回 400。"""

    setup_repository(
        monkeypatch,
        None,
    )

    response = client.post(
        "/api/v1/repositories/1/diagnose/problem",
        json=make_payload(),
    )

    assert response.status_code == 400


def test_http_empty_problem_description(client):
    """测试空问题描述返回 422。"""

    response = client.post(
        "/api/v1/repositories/1/diagnose/problem",
        json={
            "problem_description": "   "
        },
    )

    assert response.status_code == 422


def test_http_long_problem_description(client):
    """测试超长问题描述返回 422。"""

    response = client.post(
        "/api/v1/repositories/1/diagnose/problem",
        json={
            "problem_description": "a" * 5001
        },
    )

    assert response.status_code == 422


def test_http_llm_error(
    client,
    monkeypatch,
    tmp_path,
):
    """测试 LLM 异常转换为 HTTP 502。"""

    setup_repository(
        monkeypatch,
        str(tmp_path),
    )

    def fake_retrieve(**kwargs):
        raise LLMClientError(
            "Mock LLM API error"
        )

    monkeypatch.setattr(
        diagnosis_route,
        "retrieve_problem_context_with_understanding",
        fake_retrieve,
    )

    response = client.post(
        "/api/v1/repositories/1/diagnose/problem",
        json=make_payload(),
    )

    assert response.status_code == 502
