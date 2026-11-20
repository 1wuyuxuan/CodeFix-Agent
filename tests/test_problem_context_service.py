
from types import SimpleNamespace

import pytest

from app.services import problem_context_service


class FakeLLMClient:
    """模拟 LLM 客户端。"""

    def __init__(self, content):
        self.content = content
        self.last_kwargs = None
        self.closed = False

    def generate(self, **kwargs):
        self.last_kwargs = kwargs

        return SimpleNamespace(
            content=self.content,
            model="fake-model",
            request_id="test-request-001",
            prompt_tokens=100,
            completion_tokens=50,
            total_tokens=150,
            finish_reason="stop",
            latency_ms=120.5,
        )

    def close(self):
        self.closed = True


def test_merge_keywords():
    """测试关键词合并和去重。"""

    result = problem_context_service._merge_keywords(
        search_terms=[
            "login",
            "token",
            "authentication",
        ],
        identifier_hints=[
            "login_user",
            "TOKEN",
            "validate_token",
        ],
    )

    assert result == [
        "login",
        "token",
        "authentication",
        "login_user",
        "validate_token",
    ]


def test_retrieve_problem_context_with_understanding_success(
    monkeypatch,
):
    """测试查询理解与代码检索的完整整合。"""

    fake_client = FakeLLMClient(
        """
        {
            "problem_summary": "登录成功后认证状态没有正确更新",
            "search_terms": [
                "authentication",
                "token",
                "登录"
            ],
            "identifier_hints": [
                "login_user",
                "TOKEN"
            ]
        }
        """
    )

    calls = {}

    fake_retrieval_result = {
        "repository_id": 1,
        "repository_path": "E:/study/projects/demo",
        "matched_files": [
            {
                "file": "app/auth.py",
                "score": 20,
            }
        ],
        "candidate_functions": [
            {
                "name": "login_user",
                "file": "app/auth.py",
            }
        ],
        "related_functions": [],
        "retrieval_summary": {
            "indexed_file_count": 10,
            "matched_file_count": 1,
            "candidate_function_count": 1,
            "related_function_count": 0,
        },
    }

    def fake_retrieve(**kwargs):
        calls.update(kwargs)
        return fake_retrieval_result

    monkeypatch.setattr(
        problem_context_service,
        "retrieve_problem_context",
        fake_retrieve,
    )

    problem_description = (
        "登录成功后仍然显示未登录，"
        "怀疑 login_user 中的 Token 验证存在问题。"
    )

    result = (
        problem_context_service
        .retrieve_problem_context_with_understanding(
            db=None,
            repository_id=1,
            problem_description=problem_description,
            llm_client=fake_client,
            max_files=5,
            max_functions=10,
            max_related_functions=8,
        )
    )

    # 1. 检查查询理解结果
    assert result["problem_summary"] == (
        "登录成功后认证状态没有正确更新"
    )

    assert result["query_understanding"][
        "llm_metadata"
    ]["model"] == "fake-model"

    # 2. 检查关键词合并和去重
    assert result["search_terms"] == [
        "authentication",
        "token",
        "登录",
        "login_user",
    ]

    # 3. 检查是否正确调用代码检索器
    assert calls["repository_id"] == 1

    assert calls["problem_description"] == (
        problem_description
    )

    assert calls["keywords"] == result["search_terms"]

    # 4. 检查检索参数传递
    assert calls["max_files"] == 5

    assert calls["max_functions"] == 10

    assert calls["max_related_functions"] == 8

    # 5. 检查检索结果
    assert result["retrieval"] == fake_retrieval_result

    assert result["retrieval"]["matched_files"][0][
        "file"
    ] == "app/auth.py"

    # 6. 检查整体统计
    assert result["pipeline_summary"] == {
        "search_keyword_count": 4,
        "matched_file_count": 1,
        "candidate_function_count": 1,
        "related_function_count": 0,
    }

    # 7. 外部传入的客户端不应被关闭
    assert fake_client.closed is False


def test_retrieve_problem_context_empty_description(
    monkeypatch,
):
    """测试空问题描述不会调用 LLM 或检索器。"""

    fake_client = FakeLLMClient("{}")

    def unexpected_retrieval(**kwargs):
        raise AssertionError(
            "Retrieval should not run"
        )

    monkeypatch.setattr(
        problem_context_service,
        "retrieve_problem_context",
        unexpected_retrieval,
    )

    with pytest.raises(ValueError):
        (
            problem_context_service
            .retrieve_problem_context_with_understanding(
                db=None,
                repository_id=1,
                problem_description=" ",
                llm_client=fake_client,
            )
        )

    assert fake_client.last_kwargs is None
