
from types import SimpleNamespace

import pytest
from openai import OpenAIError

import app.services.llm_client as llm_client_module

from app.services.llm_client import (
    LLMClient,
    LLMClientError,
    LLMResponse,
)


class FakeCompletions:
    """模拟 OpenAI Chat Completions 接口。"""

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.last_kwargs = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs

        if self.error is not None:
            raise self.error

        return self.response


class FakeSDKClient:
    """模拟 OpenAI SDK 客户端。"""

    def __init__(self, response=None, error=None):
        self.chat = SimpleNamespace(
            completions=FakeCompletions(
                response=response,
                error=error,
            )
        )

        self.closed = False

    def close(self):
        self.closed = True


def make_response(content="这是模拟的模型回复。"):
    """构造模拟的 DeepSeek API 响应。"""

    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=content,
                ),
                finish_reason="stop",
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=100,
            completion_tokens=50,
            total_tokens=150,
            completion_tokens_details=SimpleNamespace(
                reasoning_tokens=10,
            ),
        ),
        model="deepseek-flash",
        _request_id="test-request-id",
    )


def setup_client(monkeypatch, response=None, error=None, **kwargs):
    """创建使用 Mock 的 LLMClient。"""

    fake_sdk = FakeSDKClient(
        response=response,
        error=error,
    )

    captured_config = {}

    def fake_openai(**config):
        captured_config.update(config)
        return fake_sdk

    monkeypatch.setattr(
        llm_client_module,
        "OpenAI",
        fake_openai,
    )

    monkeypatch.setenv(
        "DEEPSEEK_API_KEY",
        "test-api-key",
    )

    client = LLMClient(**kwargs)

    return client, fake_sdk, captured_config


def test_generate_success(monkeypatch):
    """测试正常调用模型并返回结果。"""

    response = make_response()

    client, fake_sdk, _ = setup_client(
        monkeypatch,
        response=response,
    )

    result = client.generate(
        system_prompt="你是一个代码审查助手。",
        user_prompt="请检查这段代码是否存在 Bug。",
        max_tokens=2048,
        temperature=0.1,
        thinking=False,
    )

    assert isinstance(result, LLMResponse)

    assert result.content == "这是模拟的模型回复。"
    assert result.model == "deepseek-flash"
    assert result.request_id == "test-request-id"

    assert result.prompt_tokens == 100
    assert result.completion_tokens == 50
    assert result.total_tokens == 150

    assert result.finish_reason == "stop"
    assert result.latency_ms >= 0

    assert fake_sdk.chat.completions.last_kwargs["max_tokens"] == 2048
    assert fake_sdk.chat.completions.last_kwargs["temperature"] == 0.1

    assert fake_sdk.chat.completions.last_kwargs["stream"] is False


    # 检查 Thinking 模式默认关闭
    assert fake_sdk.chat.completions.last_kwargs["extra_body"] == {
        "thinking": {
            "type": "disabled"
        }
    }


def test_generate_empty_choices(monkeypatch):
    """测试模型没有返回任何候选结果。"""

    response = SimpleNamespace(
        choices=[],
        usage=None,
        model="deepseek-flash",
    )

    client, _, _ = setup_client(
        monkeypatch,
        response=response,
    )

    with pytest.raises(
        LLMClientError,
        match="no completion choices",
    ):
        client.generate(
            system_prompt="system",
            user_prompt="user",
        )


def test_generate_empty_content(monkeypatch):
    """测试模型返回空内容。"""

    response = make_response(content="   ")

    client, _, _ = setup_client(
        monkeypatch,
        response=response,
    )

    with pytest.raises(
        LLMClientError,
        match="empty content",
    ):
        client.generate(
            system_prompt="system",
            user_prompt="user",
        )


def test_generate_wraps_openai_error(monkeypatch):
    """测试 OpenAI SDK 异常转换。"""

    client, _, _ = setup_client(
        monkeypatch,
        error=OpenAIError("Mock API error"),
    )

    with pytest.raises(
        LLMClientError,
        match="LLM request failed",
    ):
        client.generate(
            system_prompt="system",
            user_prompt="user",
        )


def test_token_usage_statistics(monkeypatch):
    """测试 Token 使用量统计。"""

    response = make_response()

    client, _, _ = setup_client(
        monkeypatch,
        response=response,
    )

    result = client.generate(
        system_prompt="system",
        user_prompt="user",
    )

    assert result.prompt_tokens == 100
    assert result.completion_tokens == 50
    assert result.total_tokens == 150

    assert (
        result.prompt_tokens + result.completion_tokens
        == result.total_tokens
    )


def test_openai_client_configuration(monkeypatch):
    """测试 OpenAI 客户端初始化参数。"""

    client, _, config = setup_client(
        monkeypatch,
        api_key="custom-api-key",
        base_url="https://example.com/v1/",
        model="custom-model",
        timeout_seconds=30,
        max_retries=3,
    )

    assert config["api_key"] == "custom-api-key"
    assert config["base_url"] == "https://example.com/v1"
    assert config["timeout"] == 30
    assert config["max_retries"] == 3

    assert client.model == "custom-model"


def test_missing_api_key(monkeypatch):
    """测试 API Key 缺失时的异常处理。"""

    monkeypatch.setenv(
        "DEEPSEEK_API_KEY",
        "",
    )

    with pytest.raises(
        ValueError,
        match="DEEPSEEK_API_KEY",
    ):
        LLMClient()


def test_invalid_timeout(monkeypatch):
    """测试无效超时时间。"""

    with pytest.raises(
        ValueError,
        match="timeout",
    ):
        LLMClient(
            api_key="test-api-key",
            timeout_seconds=0,
        )


def test_invalid_max_retries(monkeypatch):
    """测试无效重试次数。"""

    with pytest.raises(
        ValueError,
        match="retries",
    ):
        LLMClient(
            api_key="test-api-key",
            max_retries=-1,
        )


def test_close_client(monkeypatch):
    """测试 HTTP 客户端资源释放。"""

    client, fake_sdk, _ = setup_client(
        monkeypatch,
    )

    assert fake_sdk.closed is False

    client.close()

    assert fake_sdk.closed is True


@pytest.mark.parametrize(
    ("system_prompt", "user_prompt", "max_tokens", "temperature"),
    [
        ("", "user", 4096, None),
        ("system", " ", 4096, None),
        ("system", "user", 0, None),
        ("system", "user", 4096, -0.1),
        ("system", "user", 4096, 2.1),
    ],
)
def test_generate_invalid_parameters(
    monkeypatch,
    system_prompt,
    user_prompt,
    max_tokens,
    temperature,
):
    """测试模型调用参数验证。"""

    client, fake_sdk, _ = setup_client(monkeypatch)

    with pytest.raises(ValueError):
        client.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            temperature=temperature,
        )

    # 参数无效时，不应该真正发送 API 请求
    assert fake_sdk.chat.completions.last_kwargs is None

def test_generate_thinking_and_response_format(monkeypatch):
    """测试 Thinking 模式和 JSON 输出格式。"""

    client, fake_sdk, _ = setup_client(
        monkeypatch,
        response=make_response(),
    )

    response_format = {
        "type": "json_object"
    }

    client.generate(
        system_prompt="system",
        user_prompt="user",
        thinking=True,
        response_format=response_format,
    )

    kwargs = fake_sdk.chat.completions.last_kwargs

    assert kwargs["extra_body"] == {
        "thinking": {
            "type": "enabled"
        }
    }

    assert kwargs["response_format"] == response_format


class FakeAPIException(Exception):
    """模拟不同类型的 API 异常。"""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


@pytest.mark.parametrize(
    ("exception_name", "error_message", "expected_message"),
    [
        (
            "AuthenticationError",
            "Invalid API key",
            "authentication failed",
        ),
        (
            "RateLimitError",
            "Too many requests",
            "rate limit exceeded",
        ),
        (
            "APITimeoutError",
            "Request timeout",
            "request timed out",
        ),
        (
            "APIConnectionError",
            "Connection failed",
            "Failed to connect",
        ),
        (
            "APIStatusError",
            "Server error",
            "HTTP 500",
        ),
    ],
)
def test_generate_specific_api_errors(
    monkeypatch,
    exception_name,
    error_message,
    expected_message,
):
    """测试不同 API 异常的分类处理。"""

    # 将对应的 SDK 异常替换为模拟异常
    monkeypatch.setattr(
        llm_client_module,
        exception_name,
        FakeAPIException,
    )

    status_code = 500 if exception_name == "APIStatusError" else None

    error = FakeAPIException(
        error_message,
        status_code=status_code,
    )

    client, _, _ = setup_client(
        monkeypatch,
        error=error,
    )

    with pytest.raises(
        LLMClientError,
        match=expected_message,
    ):
        client.generate(
            system_prompt="system",
            user_prompt="user",
        )
