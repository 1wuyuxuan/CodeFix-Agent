
from app.services.llm_client import LLMClient

client = None

try:
    # 1. 初始化客户端
    client = LLMClient()

    print("正在调用 DeepSeek API...")

    # 2. 发送测试请求
    response = client.generate(
        system_prompt=(
            "你是一名 Python 代码审查工程师，"
            "负责识别代码中的潜在 Bug。"
        ),
        user_prompt="""
请分析下面这段 Python 代码是否存在 Bug。

def divide(a, b):
    return a / (b - 1)

请指出：
1. 是否存在 Bug
2. Bug 出现的原因
3. 应该如何修改
""",
        max_tokens=512,
        temperature=0.1,
        thinking=False,
    )

    # 3. 输出模型结果
    print("\n========== DeepSeek 返回结果 ==========")
    print(response.content)

    print("\n========== 调用统计 ==========")
    print("模型:", response.model)
    print("请求 ID:", response.request_id)
    print("Prompt Tokens:", response.prompt_tokens)
    print("Completion Tokens:", response.completion_tokens)
    print("Total Tokens:", response.total_tokens)
    print("耗时:", response.latency_ms, "ms")

    print("\nDeepSeek API 调用成功！")

finally:
    # 4. 释放客户端资源
    if client is not None:
        client.close()
