
import subprocess
import sys

import pytest

from app.services.test_runner import run_pytest


def test_run_pytest_success(
    tmp_path,
    monkeypatch,
):
    """测试执行成功。"""

    calls = {}

    def fake_run(command, **kwargs):
        calls["command"] = command
        calls.update(kwargs)

        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout="3 passed in 0.12s",
            stderr="",
        )

    monkeypatch.setattr(
        "app.services.test_runner.subprocess.run",
        fake_run,
    )

    result = run_pytest(tmp_path)

    assert result.passed is True
    assert result.return_code == 0
    assert result.timed_out is False
    assert "3 passed" in result.output

    assert calls["command"] == [
        sys.executable,
        "-m",
        "pytest",
        "-q",
    ]

    assert calls["cwd"] == tmp_path.resolve()
    assert calls["timeout"] == 120.0
    assert calls["capture_output"] is True


def test_run_pytest_failure(
    tmp_path,
    monkeypatch,
):
    """测试执行失败。"""

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(
            args=command,
            returncode=1,
            stdout="1 failed, 2 passed",
            stderr="AssertionError",
        )

    monkeypatch.setattr(
        "app.services.test_runner.subprocess.run",
        fake_run,
    )

    result = run_pytest(tmp_path)

    assert result.passed is False
    assert result.return_code == 1
    assert result.timed_out is False
    assert "1 failed" in result.output
    assert "AssertionError" in result.output


def test_run_pytest_timeout(
    tmp_path,
    monkeypatch,
):
    """测试执行超时。"""

    def fake_run(command, **kwargs):
        raise subprocess.TimeoutExpired(
            cmd=command,
            timeout=5,
            output=b"partial stdout",
            stderr=b"partial stderr",
        )

    monkeypatch.setattr(
        "app.services.test_runner.subprocess.run",
        fake_run,
    )

    result = run_pytest(
        tmp_path,
        timeout_seconds=5,
    )

    assert result.passed is False
    assert result.return_code is None
    assert result.timed_out is True

    assert "partial stdout" in result.output
    assert "partial stderr" in result.output
    assert "timed out" in result.output


@pytest.mark.parametrize(
    "timeout",
    [0, -1],
)
def test_run_pytest_invalid_timeout(
    tmp_path,
    timeout,
):
    """测试非法超时时间。"""

    with pytest.raises(ValueError):
        run_pytest(
            tmp_path,
            timeout_seconds=timeout,
        )


def test_run_pytest_missing_repository(
    tmp_path,
):
    """测试仓库目录不存在。"""

    missing_path = tmp_path / "missing"

    with pytest.raises(NotADirectoryError):
        run_pytest(missing_path)


def test_run_pytest_empty_output(
    tmp_path,
    monkeypatch,
):
    """测试 pytest 没有输出时的处理。"""

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=None,
            stderr=None,
        )

    monkeypatch.setattr(
        "app.services.test_runner.subprocess.run",
        fake_run,
    )

    result = run_pytest(tmp_path)

    assert result.passed is True
    assert result.return_code == 0
    assert result.output == ""
    assert result.timed_out is False
