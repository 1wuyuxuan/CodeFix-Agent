
import os
import time
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from openai import (
    OpenAI,
    OpenAIError,
    AuthenticationError,
    RateLimitError,
    APITimeoutError,
    APIConnectionError,
    APIStatusError,
)


# 获取项目根目录
BASE_DIR = Path(__file__).resolve().parents[2]

# 加载环境变量
load_dotenv(BASE_DIR / ".env")


class LLMClientError(RuntimeError):
    """LLM 客户端统一异常。"""


@dataclass(frozen=True)
class LLMResponse:
    """LLM 模型调用结果。"""

    content: str
    model: str
    request_id: str | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    finish_reason: str | None
    latency_ms: float


class LLMClient:
    """基于 OpenAI 兼容接口的 LLM 客户端。"""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ):
        # 1. 读取 API 配置
        self.api_key = (
            api_key or os.getenv("DEEPSEEK_API_KEY", "")
        ).strip()

        self.base_url = (
            base_url
            or os.getenv(
                "DEEPSEEK_BASE_URL",
                "https://api.deepseek.com",
            )
        ).strip().rstrip("/")

        self.model = (
            model
            or os.getenv(
                "DEEPSEEK_MODEL",
                "deepseek-flash",
            )
        ).strip()

        # 2. 读取超时和重试配置
        self.timeout_seconds = (
            float(timeout_seconds)
            if timeout_seconds is not None
            else float(
                os.getenv("LLM_TIMEOUT_SECONDS", "60")
            )
        )

        self.max_retries = (
            int(max_retries)
            if max_retries is not None
            else int(
                os.getenv("LLM_MAX_RETRIES", "2")
            )
        )

        # 3. 检查配置
        if not self.api_key:
            raise ValueError(
                "DEEPSEEK_API_KEY is not configured"
            )

        if not self.base_url or not self.model:
            raise ValueError(
                "LLM base URL and model are required"
            )

        if self.timeout_seconds <= 0:
            raise ValueError(
                "LLM timeout must be greater than 0"
            )

        if self.max_retries < 0:
            raise ValueError(
                "LLM max retries cannot be negative"
            )

        # 4. 初始化 OpenAI 兼容客户端
        self.client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=self.timeout_seconds,
            max_retries=self.max_retries,
        )

    def generate(
            self,
            system_prompt: str,
            user_prompt: str,
            max_tokens: int = 4096,
            temperature: float | None = None,
            thinking: bool = False,
            response_format: dict | None = None,
    ) -> LLMResponse:
        """发送 Prompt 并获取模型生成结果。"""

        # 1. 检查输入
        if not system_prompt.strip():
            raise ValueError(
                "system_prompt cannot be empty"
            )

        if not user_prompt.strip():
            raise ValueError(
                "user_prompt cannot be empty"
            )

        if max_tokens <= 0:
            raise ValueError(
                "max_tokens must be greater than 0"
            )

        if temperature is not None:
            if not 0 <= temperature <= 2:
                raise ValueError(
                    "temperature must be between 0 and 2"
                )

        # 2. 构建请求参数
        request_params = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": user_prompt,
                },
            ],
            "max_tokens": max_tokens,
            "stream": False,

            # 显式控制 DeepSeek 思考模式
            "extra_body": {
                "thinking": {
                    "type": "enabled" if thinking else "disabled"
                }
            },
        }

        if temperature is not None:
            request_params["temperature"] = temperature

        if response_format is not None:
            request_params["response_format"] = response_format

        # 3. 调用模型
        start_time = time.perf_counter()

        try:
            response = self.client.chat.completions.create(
                **request_params
            )

        except AuthenticationError as exc:
            raise LLMClientError(
                "DeepSeek API authentication failed. "
                "Please check your API key."
            ) from exc

        except RateLimitError as exc:
            raise LLMClientError(
                "DeepSeek API rate limit exceeded."
            ) from exc

        except APITimeoutError as exc:
            raise LLMClientError(
                "DeepSeek API request timed out."
            ) from exc

        except APIConnectionError as exc:
            raise LLMClientError(
                "Failed to connect to DeepSeek API."
            ) from exc

        except APIStatusError as exc:
            raise LLMClientError(
                f"DeepSeek API returned HTTP "
                f"{exc.status_code}: {exc}"
            ) from exc

        except OpenAIError as exc:
            raise LLMClientError(
                f"LLM request failed: {exc}"
            ) from exc

        # 4. 计算请求耗时
        latency_ms = round(
            (time.perf_counter() - start_time) * 1000,
            2,
        )

        # 5. 检查模型是否返回有效结果
        if not response.choices:
            raise LLMClientError(
                "DeepSeek returned no completion choices"
            )

        choice = response.choices[0]

        # 6. 提取 Token 使用情况
        usage = response.usage

        prompt_tokens = (
            getattr(usage, "prompt_tokens", 0) or 0
        )

        completion_tokens = (
            getattr(usage, "completion_tokens", 0) or 0
        )

        total_tokens = (
            getattr(usage, "total_tokens", 0) or 0
        )

        # 7. 提取模型回复
        content = choice.message.content

        if not isinstance(content, str) or not content.strip():
            completion_details = getattr(
                usage,
                "completion_tokens_details",
                None,
            )

            reasoning_tokens = getattr(
                completion_details,
                "reasoning_tokens",
                None,
            )

            raise LLMClientError(
                "DeepSeek returned empty content. "
                f"finish_reason={choice.finish_reason}; "
                f"reasoning_tokens={reasoning_tokens}; "
                f"completion_tokens={completion_tokens}"
            )

        # 8. 返回标准化结果
        return LLMResponse(
            content=content,
            model=response.model or self.model,
            request_id=getattr(
                response,
                "_request_id",
                None,
            ),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            finish_reason=choice.finish_reason,
            latency_ms=latency_ms,
        )

    def close(self) -> None:
        """关闭 HTTP 客户端。"""

        self.client.close()
