
import json

from pathlib import Path
from types import SimpleNamespace

import pytest

import app.services.diagnosis as diagnosis_service

from app.services.diagnosis_parser import DiagnosisParserError


def make_llm_response(content):
    """构造模拟的 DeepSeek 响应。"""

    return SimpleNamespace(
        content=content,
        model="deepseek-flash",
        request_id="test-request-id",
        prompt_tokens=100,
        completion_tokens=50,
        total_tokens=150,
        finish_reason="stop",
        latency_ms=1200.0,
    )


def make_diagnosis_content():
    """构造合法的 LLM 诊断结果。"""

    data = {
        "overall_assessment": "代码存在一个待检查的问题。",
        "findings": [
            {
                "title": "示例代码问题",
                "severity": "low",
                "bug_type": "逻辑问题",
                "file": "app/sample.py",
                "line": 2,
                "description": "这是一个测试用的诊断问题。",
                "evidence": "def target():",
                "root_cause": "测试根本原因。",
                "suggested_fix": "测试修复建议。",
                "confidence": 0.9,
            }
        ],
        "test_recommendations": [
            "增加对应的单元测试。"
        ],
        "summary": "发现一个待检查的问题。",
    }

    return json.dumps(data, ensure_ascii=False)


class FakeLLMClient:
    """模拟 LLM Client，不产生真实 API 请求。"""

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.closed = False
        self.generate_kwargs = None

    def generate(self, **kwargs):
        self.generate_kwargs = kwargs

        if self.error is not None:
            raise self.error

        return self.response

    def close(self):
        self.closed = True


def setup_pipeline(monkeypatch, root):
    """模拟 Git 分析和 Prompt 构建。"""

    sample_file = root / "app" / "sample.py"
    sample_file.parent.mkdir(parents=True, exist_ok=True)

    sample_file.write_text(
        "x = 1\n"
        "def target():\n"
        "    return x\n",
        encoding="utf-8",
    )

    change_result = {
        "summary": {
            "total_changed_file_count": 1,
            "python_file_count": 1,
            "affected_symbol_count": 1,
            "parse_error_file_count": 0,
        },
        "files": [
            {
                "path": "app/sample.py",
                "analysis_status": "ok",
                "new_changed_lines": [2],
            },
            {
                "path": "README.md",
                "analysis_status": "unsupported_language",
                "new_changed_lines": [1],
            },
        ],
    }

    prompt_result = {
        "system_prompt": "你是一个代码审查助手。",
        "user_prompt": "请分析代码变更。",
        "metadata": {
            "input_char_count": 1000,
            "max_chars": 30000,
        },
    }

    monkeypatch.setattr(
        diagnosis_service,
        "analyze_repository_changes",
        lambda path: change_result,
    )

    monkeypatch.setattr(
        diagnosis_service,
        "build_repository_diagnosis_prompt",
        lambda path, max_chars: prompt_result,
    )


def test_build_changed_line_map():
    """测试 Git 变更行号映射。"""

    change_result = {
        "files": [
            {
                "path": "app\\services\\test.py",
                "analysis_status": "ok",
                "new_changed_lines": [1, 2, 3],
            },
            {
                "path": "README.md",
                "analysis_status": "unsupported_language",
                "new_changed_lines": [1],
            },
            {
                "path": "app/error.py",
                "analysis_status": "error",
                "new_changed_lines": [5],
            },
        ]
    }

    result = diagnosis_service._build_changed_line_map(
        change_result
    )

    assert result == {
        "app/services/test.py": {1, 2, 3}
    }


def test_diagnose_repository_success(monkeypatch, tmp_path):
    """测试完整诊断流程。"""

    setup_pipeline(monkeypatch, tmp_path)

    client = FakeLLMClient(
        response=make_llm_response(
            make_diagnosis_content()
        )
    )

    result = diagnosis_service.diagnose_repository(
        repository_path=tmp_path,
        llm_client=client,
        max_chars=30000,
        max_tokens=4096,
    )

    # 检查仓库路径
    assert result["repository_path"] == str(tmp_path.resolve())

    # 检查结构化诊断结果
    diagnosis = result["diagnosis"]

    assert diagnosis["overall_assessment"]
    assert len(diagnosis["findings"]) == 1

    finding = diagnosis["findings"][0]

    assert finding["file"] == "app/sample.py"
    assert finding["line"] == 2

    # 检查代码证据与变更行验证
    messages = finding["validation_messages"]

    assert any(
        "代码证据" in message and "匹配成功" in message
        for message in messages
    )

    assert any(
        "属于本次新增或修改" in message
        for message in messages
    )

    # 检查原始 LLM 输出
    assert result["raw_llm_response"] == client.response.content

    # 检查 Prompt 信息
    assert result["prompt_metadata"]["max_chars"] == 30000

    # 检查 LLM 调用信息
    assert result["llm_metadata"]["model"] == "deepseek-flash"
    assert result["llm_metadata"]["total_tokens"] == 150

    # 检查 Git 变更统计
    assert result["change_metadata"]["python_file_count"] == 1

    # 检查验证统计
    assert result["validation_summary"]["total_findings"] == 1

    status = finding["validation_status"]

    assert result["validation_summary"]["status_counts"] == {
        status: 1
    }

    # 外部传入的客户端不应被关闭
    assert client.closed is False

    # 检查 LLM 调用参数
    assert client.generate_kwargs["system_prompt"] == (
        "你是一个代码审查助手。"
    )

    assert client.generate_kwargs["user_prompt"] == (
        "请分析代码变更。"
    )

    assert client.generate_kwargs["max_tokens"] == 4096

    assert client.generate_kwargs["temperature"] == 0.1

def test_owned_client_closed_after_success(monkeypatch, tmp_path):
    """测试系统自行创建的 Client 在成功后关闭。"""

    setup_pipeline(monkeypatch, tmp_path)

    client = FakeLLMClient(
        response=make_llm_response(
            make_diagnosis_content()
        )
    )

    monkeypatch.setattr(
        diagnosis_service,
        "LLMClient",
        lambda: client,
    )

    diagnosis_service.diagnose_repository(
        repository_path=tmp_path,
    )

    assert client.closed is True


def test_owned_client_closed_after_llm_error(monkeypatch, tmp_path):
    """测试 LLM 调用失败后仍然关闭 Client。"""

    setup_pipeline(monkeypatch, tmp_path)

    client = FakeLLMClient(
        error=RuntimeError("Mock LLM API error")
    )

    monkeypatch.setattr(
        diagnosis_service,
        "LLMClient",
        lambda: client,
    )

    with pytest.raises(
        RuntimeError,
        match="Mock LLM API error",
    ):
        diagnosis_service.diagnose_repository(
            repository_path=tmp_path,
        )

    assert client.closed is True


def test_owned_client_closed_after_parser_error(monkeypatch, tmp_path):
    """测试 JSON 解析失败后 Client 已经关闭。"""

    setup_pipeline(monkeypatch, tmp_path)

    client = FakeLLMClient(
        response=make_llm_response(
            "这不是有效的 JSON。"
        )
    )

    monkeypatch.setattr(
        diagnosis_service,
        "LLMClient",
        lambda: client,
    )

    with pytest.raises(DiagnosisParserError):
        diagnosis_service.diagnose_repository(
            repository_path=tmp_path,
        )

    assert client.closed is True


def test_invalid_repository_path(tmp_path):
    invalid_path = tmp_path / "nonexistent_repository"

    with pytest.raises(NotADirectoryError):
        diagnosis_service.diagnose_repository(
            repository_path=invalid_path,
        )

def test_external_client_not_closed_after_error(
    monkeypatch,
    tmp_path,
):
    """测试外部传入的 Client 在调用失败后不会被关闭。"""

    setup_pipeline(monkeypatch, tmp_path)

    client = FakeLLMClient(
        error=RuntimeError("Mock LLM API error")
    )

    with pytest.raises(
        RuntimeError,
        match="Mock LLM API error",
    ):
        diagnosis_service.diagnose_repository(
            repository_path=tmp_path,
            llm_client=client,
        )

    assert client.closed is False

def test_diagnose_repository_with_problem_context(
    monkeypatch,
    tmp_path,
):
    """测试问题检索上下文能够传递到 Prompt Builder。"""

    setup_pipeline(monkeypatch, tmp_path)

    captured = {}

    def fake_build_prompt(
        path,
        max_chars,
        problem_context=None,
    ):
        captured["problem_context"] = problem_context

        return {
            "system_prompt": "代码诊断助手",
            "user_prompt": "结合用户问题分析代码",
            "metadata": {
                "max_chars": max_chars,
            },
        }

    monkeypatch.setattr(
        diagnosis_service,
        "build_repository_diagnosis_prompt",
        fake_build_prompt,
    )

    problem_context = {
        "problem_description": "登录功能出现异常",
        "problem_summary": "用户登录验证失败",
        "search_terms": [
            "login",
            "authentication",
        ],
        "retrieval": {
            "matched_files": [
                {
                    "file": "app/auth.py",
                }
            ],
            "candidate_functions": [
                {
                    "name": "login_user",
                }
            ],
            "related_functions": [],
            "retrieval_summary": {},
        },
    }

    client = FakeLLMClient(
        response=make_llm_response(
            make_diagnosis_content()
        )
    )

    diagnosis_service.diagnose_repository(
        repository_path=tmp_path,
        llm_client=client,
        problem_context=problem_context,
    )

    assert captured["problem_context"] is problem_context

    assert client.generate_kwargs["system_prompt"] == (
        "代码诊断助手"
    )

    assert client.generate_kwargs["user_prompt"] == (
        "结合用户问题分析代码"
    )

    assert client.closed is False