
from types import SimpleNamespace

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.db.session import get_db

import app.api.routes.diagnosis as diagnosis_route

from app.services.llm_client import LLMClientError
from app.services.diagnosis_parser import DiagnosisParserError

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

    def fake_diagnose_repository(**kwargs):
        """模拟完整的仓库诊断结果。"""

        return {
            "repository_path": str(tmp_path),

            "diagnosis": {
                "overall_assessment": "未发现明确的严重问题",
                "findings": [],
                "test_recommendations": [],
                "summary": "本次测试诊断已完成。",
            },

            "raw_llm_response": "{}",

            "prompt_metadata": {},

            "llm_metadata": {
                "model": "test-model",
                "request_id": "test-request",
                "prompt_tokens": 10,
                "completion_tokens": 10,
                "total_tokens": 20,
                "finish_reason": "stop",
                "latency_ms": 1.0,
            },

            "change_metadata": {},

            "validation_summary": {
                "total_findings": 0,
                "status_counts": {},
            },
        }

    monkeypatch.setattr(
        diagnosis_route,
        "diagnose_repository",
        fake_diagnose_repository,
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


def test_http_repository_diagnosis_success(
    client,
    monkeypatch,
    tmp_path,
):
    """测试普通仓库诊断成功及响应模型校验。"""

    setup_repository(
        monkeypatch,
        str(tmp_path),
    )

    def fake_diagnose_repository(**kwargs):
        return {
            "repository_path": str(tmp_path),

            "diagnosis": {
                "overall_assessment": "发现一个需要关注的问题",
                "findings": [],
                "test_recommendations": [
                    "建议补充单元测试",
                ],
                "summary": "仓库诊断已完成。",
            },

            "raw_llm_response": "{}",

            "prompt_metadata": {},

            "llm_metadata": {
                "model": "test-model",
                "request_id": "test-request",
                "prompt_tokens": 10,
                "completion_tokens": 10,
                "total_tokens": 20,
                "finish_reason": "stop",
                "latency_ms": 1.0,
            },

            "change_metadata": {},

            "validation_summary": {
                "total_findings": 0,
                "status_counts": {},
            },
        }

    monkeypatch.setattr(
        diagnosis_route,
        "diagnose_repository",
        fake_diagnose_repository,
    )

    response = client.post(
        "/api/v1/repositories/1/diagnose",
    )

    assert response.status_code == 200

    data = response.json()

    # 验证主要响应字段
    assert data["repository_path"] == str(tmp_path)
    assert "diagnosis" in data
    assert "raw_llm_response" in data
    assert "prompt_metadata" in data
    assert "llm_metadata" in data
    assert "change_metadata" in data
    assert "validation_summary" in data

    # 验证诊断内容
    assert (
        data["diagnosis"]["overall_assessment"]
        == "发现一个需要关注的问题"
    )

    assert data["diagnosis"]["test_recommendations"] == [
        "建议补充单元测试",
    ]

    # 验证 LLM 元数据
    assert data["llm_metadata"]["model"] == "test-model"
    assert data["llm_metadata"]["total_tokens"] == 20

    # 验证统计信息
    assert data["validation_summary"]["total_findings"] == 0


def test_http_repository_diagnosis_parser_error(
    client,
    monkeypatch,
    tmp_path,
):
    """测试诊断结果解析失败时返回 HTTP 502。"""

    setup_repository(
        monkeypatch,
        str(tmp_path),
    )

    def fake_diagnose_repository(**kwargs):
        raise DiagnosisParserError(
            "Unable to parse diagnosis response"
        )

    monkeypatch.setattr(
        diagnosis_route,
        "diagnose_repository",
        fake_diagnose_repository,
    )

    response = client.post(
        "/api/v1/repositories/1/diagnose",
    )

    assert response.status_code == 502

    assert response.json()["detail"] == (
        "Unable to parse diagnosis response"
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

def test_http_repository_diagnosis_success(
    client,
    monkeypatch,
    tmp_path,
):
    """测试普通仓库诊断接口成功返回完整结果。"""

    setup_repository(
        monkeypatch,
        str(tmp_path),
    )

    fake_result = {
        "repository_path": str(tmp_path),
        "diagnosis": {
            "overall_assessment": "未发现明确的严重问题",
            "findings": [],
            "test_recommendations": [],
            "summary": "本次测试诊断已完成。",
        },
        "raw_llm_response": "{}",
        "prompt_metadata": {},
        "llm_metadata": {
            "model": "test-model",
            "request_id": "test-request",
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "total_tokens": 20,
            "finish_reason": "stop",
            "latency_ms": 1.0,
        },
        "change_metadata": {},
        "validation_summary": {
            "total_findings": 0,
            "status_counts": {},
        },
    }

    monkeypatch.setattr(
        diagnosis_route,
        "diagnose_repository",
        lambda **kwargs: fake_result,
    )

    response = client.post(
        "/api/v1/repositories/1/diagnose",
    )

    assert response.status_code == 200

    data = response.json()

    assert data["repository_path"] == str(tmp_path)
    assert "diagnosis" in data
    assert data["llm_metadata"]["request_id"] == "test-request"
    assert data["validation_summary"]["total_findings"] == 0

    assert "problem_context" not in data

def test_http_repository_diagnosis_not_found(
    client,
    monkeypatch,
):
    monkeypatch.setattr(
        diagnosis_route.repository_crud,
        "get_repository",
        lambda db, repository_id: None,
    )

    response = client.post(
        "/api/v1/repositories/999/diagnose",
    )

    assert response.status_code == 404


def test_http_repository_diagnosis_missing_path(
    client,
    monkeypatch,
):
    setup_repository(monkeypatch, None)

    response = client.post(
        "/api/v1/repositories/1/diagnose",
    )

    assert response.status_code == 400


def test_http_repository_diagnosis_llm_error(
    client,
    monkeypatch,
    tmp_path,
):
    setup_repository(
        monkeypatch,
        str(tmp_path),
    )

    def fake_diagnose_repository(**kwargs):
        raise LLMClientError("Mock LLM API error")

    monkeypatch.setattr(
        diagnosis_route,
        "diagnose_repository",
        fake_diagnose_repository,
    )

    response = client.post(
        "/api/v1/repositories/1/diagnose",
    )

    assert response.status_code == 502