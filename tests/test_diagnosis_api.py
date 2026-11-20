from types import SimpleNamespace

import pytest

from fastapi import HTTPException
from pydantic import ValidationError

import app.api.routes.diagnosis as diagnosis_route

from app.schemas.diagnosis import ProblemDiagnosisRequest
from app.services.llm_client import LLMClientError
from app.services.query_understanding import QueryUnderstandingError
from app.services.diagnosis_parser import DiagnosisParserError


def make_request():
    return ProblemDiagnosisRequest(
        problem_description="登录时 token 校验失败"
    )


def setup_repository(monkeypatch, local_path):
    repository = SimpleNamespace(
        local_path=local_path
    )

    monkeypatch.setattr(
        diagnosis_route.repository_crud,
        "get_repository",
        lambda db, repository_id: repository,
    )

    return repository


def test_problem_diagnosis_success(
    monkeypatch,
    tmp_path,
):
    """测试问题驱动诊断成功。"""

    setup_repository(
        monkeypatch,
        str(tmp_path),
    )

    captured = {}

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
                "matched_file_count": 1,
            },
        },
        "pipeline_summary": {
            "matched_file_count": 1,
        },
    }

    def fake_retrieve(**kwargs):
        captured["retrieval"] = kwargs
        return problem_context

    def fake_diagnose(**kwargs):
        captured["diagnosis"] = kwargs

        return {
            "diagnosis": {
                "findings": [],
            }
        }

    monkeypatch.setattr(
        diagnosis_route,
        "retrieve_problem_context_with_understanding",
        fake_retrieve,
    )

    monkeypatch.setattr(
        diagnosis_route,
        "diagnose_repository",
        fake_diagnose,
    )

    result = diagnosis_route.run_problem_driven_diagnosis(
        repository_id=1,
        request=make_request(),
        db=None,
    )

    # 检查问题检索参数
    assert captured["retrieval"]["repository_id"] == 1

    assert (
        captured["retrieval"]["problem_description"]
        == "登录时 token 校验失败"
    )

    # 检查诊断服务参数
    assert captured["diagnosis"]["repository_path"] == str(
        tmp_path
    )

    assert (
        captured["diagnosis"]["problem_context"]
        is problem_context
    )

    # 检查返回结果
    assert "diagnosis" in result

    assert (
        result["problem_context"]["problem_summary"]
        == "登录验证异常"
    )

    assert (
        result["problem_context"]["search_terms"]
        == ["token", "login"]
    )

    assert result["problem_context"]["retrieval"] == (
        problem_context["retrieval"]
    )


def test_problem_diagnosis_repository_not_found(
    monkeypatch,
):
    """测试仓库不存在。"""

    monkeypatch.setattr(
        diagnosis_route.repository_crud,
        "get_repository",
        lambda db, repository_id: None,
    )

    with pytest.raises(HTTPException) as exc:

        diagnosis_route.run_problem_driven_diagnosis(
            repository_id=999,
            request=make_request(),
            db=None,
        )

    assert exc.value.status_code == 404


def test_problem_diagnosis_missing_local_path(
    monkeypatch,
):
    """测试仓库没有配置本地路径。"""

    setup_repository(
        monkeypatch,
        None,
    )

    with pytest.raises(HTTPException) as exc:

        diagnosis_route.run_problem_driven_diagnosis(
            repository_id=1,
            request=make_request(),
            db=None,
        )

    assert exc.value.status_code == 400


def test_problem_diagnosis_llm_error(
    monkeypatch,
    tmp_path,
):
    """测试 LLM 调用失败。"""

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

    with pytest.raises(HTTPException) as exc:

        diagnosis_route.run_problem_driven_diagnosis(
            repository_id=1,
            request=make_request(),
            db=None,
        )

    assert exc.value.status_code == 502


def test_problem_diagnosis_query_error(
    monkeypatch,
    tmp_path,
):
    """测试用户问题理解结果解析失败。"""

    setup_repository(
        monkeypatch,
        str(tmp_path),
    )

    def fake_retrieve(**kwargs):
        raise QueryUnderstandingError(
            "Invalid query understanding response"
        )

    monkeypatch.setattr(
        diagnosis_route,
        "retrieve_problem_context_with_understanding",
        fake_retrieve,
    )

    with pytest.raises(HTTPException) as exc:

        diagnosis_route.run_problem_driven_diagnosis(
            repository_id=1,
            request=make_request(),
            db=None,
        )

    assert exc.value.status_code == 502


def test_problem_diagnosis_parser_error(
    monkeypatch,
    tmp_path,
):
    """测试最终 Bug 诊断结果解析失败。"""

    setup_repository(
        monkeypatch,
        str(tmp_path),
    )

    monkeypatch.setattr(
        diagnosis_route,
        "retrieve_problem_context_with_understanding",
        lambda **kwargs: {},
    )

    def fake_diagnose(**kwargs):
        raise DiagnosisParserError(
            "Invalid diagnosis response"
        )

    monkeypatch.setattr(
        diagnosis_route,
        "diagnose_repository",
        fake_diagnose,
    )

    with pytest.raises(HTTPException) as exc:

        diagnosis_route.run_problem_driven_diagnosis(
            repository_id=1,
            request=make_request(),
            db=None,
        )

    assert exc.value.status_code == 502


def test_problem_diagnosis_rejects_empty_description():
    """测试不允许提交空问题描述。"""

    with pytest.raises(ValidationError):

        ProblemDiagnosisRequest(
            problem_description="   "
        )


def test_problem_diagnosis_rejects_long_description():
    """测试限制问题描述长度。"""

    with pytest.raises(ValidationError):

        ProblemDiagnosisRequest(
            problem_description="a" * 5001
        )