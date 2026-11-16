
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import repair_generator
from app.services.repair_generator import (
    PatchGenerationError,
    _resolve_target_file,
    _read_source_excerpt,
    _build_repair_prompt,
    _normalize_and_validate_patch,
    generate_patch,
)


VALID_PATCH = """diff --git a/sample.py b/sample.py
index 1111111..2222222 100644
--- a/sample.py
+++ b/sample.py
@@ -1,2 +1,4 @@
 def calculate_average(total, count):
+    if count == 0:
+        raise ValueError("count cannot be zero")
     return total / count
"""


class FakeLLMClient:
    """模拟 LLM 客户端。"""

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []
        self.closed = False

    def generate(self, **kwargs):
        self.calls.append(kwargs)

        if self.error:
            raise self.error

        return self.response

    def close(self):
        self.closed = True


def make_response(content=VALID_PATCH):
    """构造模拟模型响应。"""

    return SimpleNamespace(
        content=content,
        model="deepseek-flash",
        request_id="test-request-001",
        prompt_tokens=100,
        completion_tokens=80,
        total_tokens=180,
        finish_reason="stop",
        latency_ms=1200.0,
    )


def make_finding():
    """构造模拟 Bug 诊断结果。"""

    return {
        "title": "calculate_average 未处理除数为零",
        "severity": "medium",
        "bug_type": "边界条件缺失",
        "file": "sample.py",
        "line": 2,
        "description": "当 count 为零时会发生除零错误。",
        "evidence": "return total / count",
        "root_cause": "缺少除数为零的检查。",
        "suggested_fix": "在执行除法前检查 count。",
        "confidence": 0.95,
    }


# ==============================
# 1. 路径安全测试
# ==============================

def test_resolve_target_file_normal(tmp_path):
    """测试正常读取仓库内文件。"""

    file = tmp_path / "sample.py"
    file.write_text(
        "print('hello')\n",
        encoding="utf-8",
    )

    root, target, relative = _resolve_target_file(
        tmp_path,
        "sample.py",
    )

    assert root == tmp_path.resolve()
    assert target == file.resolve()
    assert relative == "sample.py"


def test_resolve_target_file_windows_separator(tmp_path):
    """测试 Windows 路径分隔符规范化。"""

    folder = tmp_path / "app"
    folder.mkdir()

    file = folder / "sample.py"
    file.write_text("pass\n", encoding="utf-8")

    _, target, relative = _resolve_target_file(
        tmp_path,
        r"app\sample.py",
    )

    assert target == file.resolve()
    assert relative == "app/sample.py"


@pytest.mark.parametrize(
    "relative_path",
    [
        "../outside.py",
        "C:/outside.py",
        "C:outside.py",
        "/outside.py",
        r"..\outside.py",
    ],
)
def test_resolve_target_file_rejects_unsafe_paths(
    tmp_path,
    relative_path,
):
    """测试拒绝绝对路径和路径穿越。"""

    with pytest.raises(ValueError):
        _resolve_target_file(
            tmp_path,
            relative_path,
        )


def test_resolve_target_file_missing_file(tmp_path):
    """测试目标文件不存在。"""

    with pytest.raises(FileNotFoundError):
        _resolve_target_file(
            tmp_path,
            "missing.py",
        )


# ==============================
# 2. 源码读取测试
# ==============================

def test_read_source_excerpt_includes_line_numbers(tmp_path):
    """测试源码片段包含原始行号。"""

    file = tmp_path / "sample.py"

    file.write_text(
        "line1\nline2\nline3\n",
        encoding="utf-8",
    )

    result = _read_source_excerpt(
        file,
        target_line=2,
    )

    assert "1 | line1" in result
    assert "2 | line2" in result
    assert "3 | line3" in result


def test_read_source_excerpt_respects_max_lines(tmp_path):
    """测试源码读取最大行数限制。"""

    file = tmp_path / "sample.py"

    file.write_text(
        "\n".join(f"line{i}" for i in range(1, 11)),
        encoding="utf-8",
    )

    result = _read_source_excerpt(
        file,
        target_line=5,
        max_source_lines=3,
    )

    assert len(result.splitlines()) == 3
    assert "5 | line5" in result


def test_read_source_excerpt_invalid_limits(tmp_path):
    """测试非法源码读取限制。"""

    file = tmp_path / "sample.py"
    file.write_text("print('hello')", encoding="utf-8")

    with pytest.raises(ValueError):
        _read_source_excerpt(
            file,
            target_line=1,
            max_source_lines=0,
        )


# ==============================
# 3. Prompt 构建测试
# ==============================

def test_build_repair_prompt():
    """测试修复 Prompt 包含必要信息。"""

    finding = make_finding()

    system_prompt, user_prompt = _build_repair_prompt(
        finding,
        "sample.py",
        "2 | return total / count",
    )

    assert "Unified Diff" in system_prompt
    assert "sample.py" in user_prompt
    assert finding["title"] in user_prompt
    assert finding["description"] in user_prompt
    assert finding["root_cause"] in user_prompt
    assert finding["suggested_fix"] in user_prompt
    assert "return total / count" in user_prompt


# ==============================
# 4. Diff 格式验证测试
# ==============================

def test_normalize_and_validate_patch_success():
    """测试有效补丁能够正常通过检查。"""

    result = _normalize_and_validate_patch(
        VALID_PATCH,
        "sample.py",
    )

    assert result.startswith("diff --git")
    assert "--- a/sample.py" in result
    assert "+++ b/sample.py" in result
    assert "@@" in result


def test_normalize_and_validate_patch_empty():
    """测试空补丁被拒绝。"""

    with pytest.raises(PatchGenerationError):
        _normalize_and_validate_patch(
            "",
            "sample.py",
        )


def test_normalize_and_validate_patch_no_safe_patch():
    """测试模型无法安全修复时的处理。"""

    with pytest.raises(PatchGenerationError):
        _normalize_and_validate_patch(
            "NO_SAFE_PATCH",
            "sample.py",
        )


def test_normalize_and_validate_patch_missing_hunk():
    """测试缺少修改区块的补丁被拒绝。"""

    patch = """diff --git a/sample.py b/sample.py
--- a/sample.py
+++ b/sample.py
"""

    with pytest.raises(PatchGenerationError):
        _normalize_and_validate_patch(
            patch,
            "sample.py",
        )


def test_normalize_and_validate_patch_wrong_path():
    """测试修改了非目标文件的补丁被拒绝。"""

    patch = VALID_PATCH.replace(
        "sample.py",
        "other.py",
    )

    with pytest.raises(PatchGenerationError):
        _normalize_and_validate_patch(
            patch,
            "sample.py",
        )


# ==============================
# 5. 补丁生成主流程测试
# ==============================

def test_generate_patch_success(tmp_path):
    """测试完整补丁生成流程。"""

    file = tmp_path / "sample.py"

    file.write_text(
        "def calculate_average(total, count):\n"
        "    return total / count\n",
        encoding="utf-8",
    )

    client = FakeLLMClient(
        response=make_response(),
    )

    result = generate_patch(
        repository_path=tmp_path,
        finding=make_finding(),
        llm_client=client,
    )

    assert result.target_file == "sample.py"
    assert result.patch_diff == VALID_PATCH
    assert result.model == "deepseek-flash"
    assert result.total_tokens == 180

    assert len(client.calls) == 1
    assert client.closed is False


def test_generate_patch_rejects_invalid_patch(tmp_path):
    """测试模型返回无效补丁时抛出异常。"""

    file = tmp_path / "sample.py"
    file.write_text("pass\n", encoding="utf-8")

    client = FakeLLMClient(
        response=make_response("invalid patch"),
    )

    with pytest.raises(PatchGenerationError):
        generate_patch(
            repository_path=tmp_path,
            finding=make_finding(),
            llm_client=client,
        )

    assert client.closed is False


def test_generate_patch_external_client_not_closed(
    tmp_path,
):
    """测试外部传入的客户端不会被关闭。"""

    file = tmp_path / "sample.py"
    file.write_text("pass\n", encoding="utf-8")

    client = FakeLLMClient(
        response=make_response(),
    )

    generate_patch(
        repository_path=tmp_path,
        finding=make_finding(),
        llm_client=client,
    )

    assert client.closed is False


def test_generate_patch_owned_client_closed(
    monkeypatch,
    tmp_path,
):
    """测试模块自行创建的客户端会被关闭。"""

    file = tmp_path / "sample.py"
    file.write_text("pass\n", encoding="utf-8")

    client = FakeLLMClient(
        response=make_response(),
    )

    monkeypatch.setattr(
        repair_generator,
        "LLMClient",
        lambda: client,
    )

    generate_patch(
        repository_path=tmp_path,
        finding=make_finding(),
    )

    assert client.closed is True


def test_generate_patch_client_closed_after_error(
    monkeypatch,
    tmp_path,
):
    """测试模型调用失败后自行创建的客户端仍会关闭。"""

    file = tmp_path / "sample.py"
    file.write_text("pass\n", encoding="utf-8")

    client = FakeLLMClient(
        error=RuntimeError("Mock LLM error"),
    )

    monkeypatch.setattr(
        repair_generator,
        "LLMClient",
        lambda: client,
    )

    with pytest.raises(
        RuntimeError,
        match="Mock LLM error",
    ):
        generate_patch(
            repository_path=tmp_path,
            finding=make_finding(),
        )

    assert client.closed is True
