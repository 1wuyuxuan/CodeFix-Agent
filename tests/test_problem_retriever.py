
from types import SimpleNamespace

import pytest

from app.services import problem_retriever


def make_indexed_file(
    relative_path="app/auth.py",
    symbols=None,
    imports=None,
):
    """构造模拟数据库索引记录。"""

    return SimpleNamespace(
        relative_path=relative_path,
        language="python",
        symbols=symbols or [],
        imports=imports or [],
    )


def test_extract_search_terms():
    """测试关键词提取。"""

    terms = problem_retriever._extract_search_terms(
        "登录功能 login_user 校验失败"
    )

    assert "login_user" in terms
    assert "登录功能" in terms
    assert "校验失败" in terms


def test_retrieve_problem_context_no_matching_files(
    tmp_path,
    monkeypatch,
):
    """没有匹配文件时应返回空结果。"""

    (tmp_path / "app").mkdir()

    source = tmp_path / "app" / "utils.py"

    source.write_text(
        "def add(a, b):\n"
        "    return a + b\n",
        encoding="utf-8",
    )

    repository = SimpleNamespace(
        local_path=str(tmp_path)
    )

    record = make_indexed_file(
        relative_path="app/utils.py",
        symbols=[
            {"name": "add"}
        ],
    )

    monkeypatch.setattr(
        problem_retriever,
        "get_repository",
        lambda db, repository_id: repository,
    )

    monkeypatch.setattr(
        problem_retriever,
        "get_all_code_files",
        lambda db, repository_id: [record],
    )

    # 没有匹配文件时，不应执行 AST 分析
    def unexpected_analysis(root):
        raise AssertionError(
            "AST analysis should not run"
        )

    monkeypatch.setattr(
        problem_retriever,
        "analyze_repository_dependencies",
        unexpected_analysis,
    )

    result = problem_retriever.retrieve_problem_context(
        db=None,
        repository_id=1,
        problem_description="用户登录 token 校验失败",
        keywords=["authentication", "token"],
    )

    assert result["matched_files"] == []
    assert result["candidate_functions"] == []
    assert result["related_functions"] == []

    assert result["retrieval_summary"][
        "indexed_file_count"
    ] == 1


def test_retrieve_problem_context_with_call_relations(
    tmp_path,
    monkeypatch,
):
    """测试文件检索、函数定位及上下游关系。"""

    app_dir = tmp_path / "app"
    app_dir.mkdir()

    source = (
        "def login_user():\n"
        "    validate_token()\n"
        "    return True\n"
        "\n"
        "def validate_token():\n"
        "    return True\n"
        "\n"
        "def handle_login():\n"
        "    login_user()\n"
        "    return True\n"
    )

    (app_dir / "auth.py").write_text(
        source,
        encoding="utf-8",
    )

    repository = SimpleNamespace(
        local_path=str(tmp_path)
    )

    record = make_indexed_file(
        relative_path="app/auth.py",
        symbols=[
            {"name": "login_user"},
            {"name": "validate_token"},
            {"name": "handle_login"},
        ],
    )

    definitions = [
        {
            "kind": "function",
            "name": "login_user",
            "qualified_name": "login_user",
            "file": "app/auth.py",
            "lineno": 1,
            "end_lineno": 3,
            "parent_class": None,
            "is_async": False,
        },
        {
            "kind": "function",
            "name": "validate_token",
            "qualified_name": "validate_token",
            "file": "app/auth.py",
            "lineno": 5,
            "end_lineno": 6,
            "parent_class": None,
            "is_async": False,
        },
        {
            "kind": "function",
            "name": "handle_login",
            "qualified_name": "handle_login",
            "file": "app/auth.py",
            "lineno": 8,
            "end_lineno": 10,
            "parent_class": None,
            "is_async": False,
        },
    ]

    call_sites = [
        {
            "caller_file": "app/auth.py",
            "caller_qualified_name": "login_user",
            "candidate_targets": [
                {
                    "file": "app/auth.py",
                    "qualified_name": "validate_token",
                    "name": "validate_token",
                }
            ],
        },
        {
            "caller_file": "app/auth.py",
            "caller_qualified_name": "handle_login",
            "candidate_targets": [
                {
                    "file": "app/auth.py",
                    "qualified_name": "login_user",
                    "name": "login_user",
                }
            ],
        },
    ]

    monkeypatch.setattr(
        problem_retriever,
        "get_repository",
        lambda db, repository_id: repository,
    )

    monkeypatch.setattr(
        problem_retriever,
        "get_all_code_files",
        lambda db, repository_id: [record],
    )

    monkeypatch.setattr(
        problem_retriever,
        "analyze_repository_dependencies",
        lambda root: {
            "definitions": definitions,
            "call_sites": call_sites,
        },
    )

    result = problem_retriever.retrieve_problem_context(
        db=None,
        repository_id=1,
        problem_description="登录功能 login_user 出现异常",
        keywords=["login_user"],
        max_functions=1,
    )

    # 1. 文件检索
    assert len(result["matched_files"]) == 1

    assert (
        result["matched_files"][0]["file"]
        == "app/auth.py"
    )

    # 2. 候选函数定位
    assert len(result["candidate_functions"]) == 1

    candidate = result["candidate_functions"][0]

    assert candidate["name"] == "login_user"

    # 3. 上下游函数关系
    assert "handle_login" in candidate["callers"]

    assert "validate_token" in candidate["callees"]

    # 4. 关联函数
    related_names = {
        item["name"]
        for item in result["related_functions"]
    }

    assert "handle_login" in related_names
    assert "validate_token" in related_names

    # 5. 关系类型
    related_map = {
        item["name"]: item["relations"]
        for item in result["related_functions"]
    }

    assert "caller" in related_map["handle_login"]

    assert "callee" in related_map["validate_token"]

    # 6. 源码提取
    assert "def login_user():" in candidate["source"]

    # 7. 统计信息
    assert result["retrieval_summary"][
        "candidate_function_count"
    ] == 1


def test_retrieve_problem_context_with_real_ast_analyzer(
    tmp_path,
    monkeypatch,
):
    """测试检索器能否真正调用 AST 分析器。"""

    app_dir = tmp_path / "app"
    app_dir.mkdir()

    source = (
        "def handle_login():\n"
        "    login_user()\n"
        "    return True\n"
        "\n"
        "def login_user():\n"
        "    validate_token()\n"
        "    return True\n"
        "\n"
        "def validate_token():\n"
        "    return True\n"
    )

    (app_dir / "auth.py").write_text(
        source,
        encoding="utf-8",
    )

    repository = SimpleNamespace(
        local_path=str(tmp_path)
    )

    record = make_indexed_file(
        relative_path="app/auth.py",
        symbols=[
            {"name": "handle_login"},
            {"name": "login_user"},
            {"name": "validate_token"},
        ],
    )

    monkeypatch.setattr(
        problem_retriever,
        "get_repository",
        lambda db, repository_id: repository,
    )

    monkeypatch.setattr(
        problem_retriever,
        "get_all_code_files",
        lambda db, repository_id: [record],
    )

    # 注意：这里不 Mock AST 分析器。
    # 使用项目真正的 dependency_analyzer.py。

    result = problem_retriever.retrieve_problem_context(
        db=None,
        repository_id=1,
        problem_description="login_user 登录验证异常",
        keywords=["login_user"],
        max_functions=1,
    )

    assert len(result["candidate_functions"]) == 1

    candidate = result["candidate_functions"][0]

    assert candidate["name"] == "login_user"

    # 验证上游调用关系
    assert "handle_login" in candidate["callers"]

    # 验证下游调用关系
    assert "validate_token" in candidate["callees"]

    # 验证实际源码
    assert "def login_user():" in candidate["source"]

    # 验证关联函数
    related_names = {
        item["name"]
        for item in result["related_functions"]
    }

    assert "handle_login" in related_names
    assert "validate_token" in related_names

def test_score_indexed_file_does_not_match_identifier_substrings():
    """短标识符不应匹配其他标识符中的相同字符。"""

    record = make_indexed_file(
        relative_path="app/address.py",
        symbols=[
            {"name": "address"}
        ],
    )

    source = (
        "def address():\n"
        "    return True\n"
    )

    score, matched_terms = (
        problem_retriever._score_indexed_file(
            record,
            source,
            ["add"],
        )
    )

    assert score == 0
    assert matched_terms == []

def test_contains_search_term_matches_snake_case_component():
    """短标识符应能匹配蛇形命名中的独立片段。"""

    assert problem_retriever._contains_search_term(
        "test_add_returns_sum",
        "add",
    )


def test_contains_search_term_rejects_identifier_substring():
    """短标识符不应匹配其他标识符的内部字符。"""

    assert not problem_retriever._contains_search_term(
        "address",
        "add",
    )

def test_extract_search_terms_preserves_file_path():
    """明确指定的文件路径应完整保留。"""

    terms = problem_retriever._extract_search_terms(
        "修复 app/calculator.py 中的 add 函数",
        keywords=["app/calculator.py"],
    )

    assert "app/calculator.py" in terms

def test_explicit_file_path_gets_higher_score():
    """明确指定的源文件应优先于相关测试文件。"""

    target = make_indexed_file(
        relative_path="app/calculator.py",
        symbols=[{"name": "add"}],
    )

    test_file = make_indexed_file(
        relative_path="tests/test_calculator.py",
        symbols=[{"name": "test_add_returns_sum"}],
    )

    target_score, _ = problem_retriever._score_indexed_file(
        target,
        "def add(a, b):\n    return a + b",
        ["app/calculator.py", "add"],
    )

    test_score, _ = problem_retriever._score_indexed_file(
        test_file,
        "def test_add_returns_sum():\n    assert add(2, 3) == 5",
        ["app/calculator.py", "add"],
    )

    assert target_score > test_score
