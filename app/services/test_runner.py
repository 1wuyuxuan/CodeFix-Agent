
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys


@dataclass(frozen=True)
class TestRunResult:
    __test__ = False
    """自动化测试执行结果。"""

    passed: bool
    command: str
    output: str
    return_code: int | None
    timed_out: bool = False


def _decode_output(value: str | bytes | None) -> str:
    """统一处理测试输出的编码。"""

    if value is None:
        return ""

    if isinstance(value, bytes):
        return value.decode(
            "utf-8",
            errors="replace",
        )

    return value


def _combine_output(
    stdout: str | bytes | None,
    stderr: str | bytes | None,
) -> str:
    """合并标准输出和错误输出。"""

    parts = [
        _decode_output(stdout),
        _decode_output(stderr),
    ]

    return "\n".join(
        part for part in parts if part
    ).strip()


def run_pytest(
    repository_path: str | Path,
    timeout_seconds: float = 120.0,
) -> TestRunResult:
    """
    在指定代码仓库中执行 pytest。

    1. 检查仓库目录。
    2. 使用当前 Python 解释器执行 pytest。
    3. 捕获标准输出和错误输出。
    4. 设置执行超时时间。
    5. 根据退出码判断测试结果。

    注意：
    本函数只允许对可信任的本地代码仓库使用。
    """

    if timeout_seconds <= 0:
        raise ValueError(
            "timeout_seconds must be greater than 0"
        )

    root = (
        Path(repository_path)
        .expanduser()
        .resolve()
    )

    if not root.is_dir():
        raise NotADirectoryError(
            str(root)
        )

    command_args = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
    ]

    command = (
        f'"{sys.executable}" -m pytest -q'
    )

    try:
        result = subprocess.run(
            command_args,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )

    except subprocess.TimeoutExpired as exc:

        output = _combine_output(
            exc.stdout,
            exc.stderr,
        )

        timeout_message = (
            f"pytest timed out after "
            f"{timeout_seconds:g} seconds."
        )

        if output:
            output += "\n" + timeout_message
        else:
            output = timeout_message

        return TestRunResult(
            passed=False,
            command=command,
            output=output,
            return_code=None,
            timed_out=True,
        )

    output = _combine_output(
        result.stdout,
        result.stderr,
    )

    return TestRunResult(
        passed=result.returncode == 0,
        command=command,
        output=output,
        return_code=result.returncode,
        timed_out=False,
    )
