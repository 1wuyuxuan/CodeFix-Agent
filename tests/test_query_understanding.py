
from types import SimpleNamespace

import pytest

from app.services import query_understanding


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


def test_understand_problem_query_success():
    """测试正常理解用户问题。"""

    fake_client = FakeLLMClient(
        """
        {
            "problem_summary": "登录成功后认证状态没有正确更新",
            "search_terms": [
                "login",
                "authentication",
                "token",
                "登录",
                "认证"
            ],
            "identifier_hints": [
                "login_user"
            ]
        }
        """
    )

    result = query_understanding.understand_problem_query(
        problem_description="登录成功后页面仍然显示未登录",
        llm_client=fake_client,
    )

    assert result["problem_summary"] == (
        "登录成功后认证状态没有正确更新"
    )

    assert "login" in result["search_terms"]

    assert "authentication" in result["search_terms"]

    assert "login_user" in result["identifier_hints"]

    assert result["llm_metadata"]["model"] == "fake-model"

    assert (
        fake_client.last_kwargs["response_format"]
        == {"type": "json_object"}
    )

    # 外部传入的客户端不应被关闭
    assert fake_client.closed is False


def test_understand_problem_query_markdown_json():
    """测试兼容 Markdown JSON 代码块。"""

    fake_client = FakeLLMClient(
        """
        ```json
        {
            "problem_summary": "Token 验证失败",
            "search_terms": ["token", "verify"],
            "identifier_hints": []
        }
        ```
        """
    )

    result = query_understanding.understand_problem_query(
        problem_description="Token 验证失败",
        llm_client=fake_client,
    )

    assert result["search_terms"] == [
        "token",
        "verify",
    ]


def test_understand_problem_query_invalid_json():
    """测试模型返回无效 JSON。"""

    fake_client = FakeLLMClient(
        "This is not valid JSON"
    )

    with pytest.raises(
        query_understanding.QueryUnderstandingError
    ):
        query_understanding.understand_problem_query(
            problem_description="登录失败",
            llm_client=fake_client,
        )


def test_understand_problem_query_empty_description():
    """测试拒绝空问题描述。"""

    fake_client = FakeLLMClient("{}")

    with pytest.raises(ValueError):
        query_understanding.understand_problem_query(
            problem_description=" ",
            llm_client=fake_client,
        )

    # 输入检查失败时不应该调用模型
    assert fake_client.last_kwargs is None


def test_understand_problem_query_closes_owned_client(
    monkeypatch,
):
    """测试自动创建的 LLM 客户端能够正确关闭。"""

    fake_client = FakeLLMClient(
        """
        {
            "problem_summary": "登录异常",
            "search_terms": ["login"],
            "identifier_hints": []
        }
        """
    )

    monkeypatch.setattr(
        query_understanding,
        "LLMClient",
        lambda: fake_client,
    )

    result = query_understanding.understand_problem_query(
        problem_description="登录异常",
    )

    assert result["search_terms"] == ["login"]

    assert fake_client.closed is True
