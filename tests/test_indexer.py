
from types import SimpleNamespace

import app.services.indexer as indexer_module


def test_index_repository_parse_statistics_and_errors(
    monkeypatch,
    tmp_path,
):
    """验证解析成功、解析失败和跳过统计及错误详情。"""

    fake_repository = SimpleNamespace(
        local_path=str(tmp_path),
    )

    existing_record = SimpleNamespace(
        relative_path="unchanged.py",
        content_hash="same_hash",
        language="python",
    )

    scanned_files = [
        {
            "relative_path": "unchanged.py",
            "language": "python",
            "file_size": 20,
            "content_hash": "same_hash",
            "content": "unchanged",
        },
        {
            "relative_path": "syntax_error.py",
            "language": "python",
            "file_size": 20,
            "content_hash": "syntax_hash",
            "content": "syntax_error",
        },
        {
            "relative_path": "recursion_error.py",
            "language": "python",
            "file_size": 20,
            "content_hash": "recursion_hash",
            "content": "recursion_error",
        },
        {
            "relative_path": "good.py",
            "language": "python",
            "file_size": 20,
            "content_hash": "good_hash",
            "content": "good",
        },
    ]

    # 模拟仓库查询
    monkeypatch.setattr(
        indexer_module.repository_crud,
        "get_repository",
        lambda db, repository_id: fake_repository,
    )

    # 模拟已有索引
    monkeypatch.setattr(
        indexer_module.code_file_crud,
        "get_all_code_files",
        lambda db, repository_id: [existing_record],
    )

    # 模拟文件扫描
    monkeypatch.setattr(
        indexer_module,
        "scan_repository",
        lambda root_path: scanned_files,
    )

    # 模拟不同文件的解析结果
    def fake_parse(source_code):

        if source_code == "syntax_error":
            return {
                "symbols": [],
                "imports": [],
                "parse_error": "Syntax error at line 1",
                "parse_error_type": "SyntaxError",
            }

        if source_code == "recursion_error":
            return {
                "symbols": [],
                "imports": [],
                "parse_error": "Recursion error",
                "parse_error_type": "RecursionError",
            }

        return {
            "symbols": [
                {
                    "type": "function",
                    "name": "demo",
                    "lineno": 1,
                    "end_lineno": 2,
                    "arguments": [],
                    "is_async": False,
                }
            ],
            "imports": [],
            "parse_error": None,
            "parse_error_type": None,
        }

    monkeypatch.setattr(
        indexer_module,
        "parse_python_code",
        fake_parse,
    )

    # 模拟数据库写入
    monkeypatch.setattr(
        indexer_module.code_file_crud,
        "upsert_code_files",
        lambda db, repository_id, files: files,
    )

    monkeypatch.setattr(
        indexer_module.code_file_crud,
        "delete_code_files",
        lambda db, repository_id, paths: len(paths),
    )

    # 执行真实 Indexer
    result = indexer_module.index_repository(
        db=None,
        repository_id=1,
    )

    # 验证基本统计
    assert result["python_file_count"] == 4

    assert result["python_parse_success_count"] == 1
    assert result["python_parse_error_count"] == 2
    assert result["python_parse_skipped_count"] == 1

    assert result["unchanged_file_count"] == 1
    assert result["new_file_count"] == 3
    assert result["indexed_count"] == 3

    # 验证解析错误详情
    assert len(result["parse_errors"]) == 2

    assert result["parse_errors"][0] == {
        "file": "syntax_error.py",
        "error_type": "SyntaxError",
        "error": "Syntax error at line 1",
    }

    assert result["parse_errors"][1] == {
        "file": "recursion_error.py",
        "error_type": "RecursionError",
        "error": "Recursion error",
    }
