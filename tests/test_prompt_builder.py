
import pytest

from app.services.prompt_builder import (
    build_diagnosis_prompt,
    truncate_text,
)


def make_context():
    """构造模拟的代码仓库上下文。"""

    return {
        "repository": {
            "name": "CodeFix-Agent",
        },
        "summary": {
            "total_changed_file_count": 1,
            "python_file_count": 1,
        },
        "dependency_summary": {},
        "files": [
            {
                "path": "app/sample.py",
                "status": "modified",
                "analysis_status": "ok",
                "diff": (
                    "@@ -1,2 +1,2 @@\n"
                    "-return 0\n"
                    "+return 1\n"
                ),
                "diff_truncated": False,
                "symbols": [
                    {
                        "version": "current",
                        "symbol": {
                            "name": "target",
                            "type": "function",
                            "lineno": 2,
                        },
                        "definition": {
                            "qualified_name": "target",
                            "file": "app/sample.py",
                            "lineno": 2,
                            "end_lineno": 3,
                        },
                        "source": {
                            "start_line": 2,
                            "end_line": 3,
                            "content": (
                                "def target():\n"
                                "    return 1"
                            ),
                        },
                        "upstream_callers": [],
                        "downstream_dependencies": [],
                    }
                ],
            }
        ],
    }

def make_problem_context():
    """构造模拟的问题检索上下文。"""

    return {
        "problem_description": (
            "登录成功后仍然显示未登录，"
            "怀疑 login_user 中的 Token 验证存在问题。"
        ),

        "problem_summary": (
            "登录状态未正确建立，需要检查 Token 验证。"
        ),

        "search_terms": [
            "login_user",
            "Token",
            "verify_token",
        ],

        "retrieval": {
            "matched_files": [
                {
                    "file": "app/auth.py",
                    "score": 10,
                }
            ],

            "candidate_functions": [
                {
                    "kind": "function",
                    "name": "login_user",
                    "qualified_name": "AuthService.login_user",
                    "file": "app/auth.py",
                    "lineno": 10,
                    "end_lineno": 25,
                    "score": 10.0,
                    "source": (
                        "def login_user():\n"
                        "    token = create_token()\n"
                        "    return token"
                    ),
                    "callers": [],
                    "callees": ["verify_token"],
                }
            ],

            "related_functions": [
                {
                    "name": "verify_token",
                    "qualified_name": "AuthService.verify_token",
                    "file": "app/auth.py",
                    "lineno": 30,
                    "end_lineno": 45,
                    "relations": ["callee"],
                    "related_to": [
                        "AuthService.login_user"
                    ],
                    "source": (
                        "def verify_token(token):\n"
                        "    return validate(token)"
                    ),
                }
            ],

            "retrieval_summary": {
                "indexed_file_count": 10,
                "matched_file_count": 1,
                "candidate_function_count": 1,
                "related_function_count": 1,
            },
        },
    }

def test_truncate_text_normal():
    text, truncated = truncate_text(
        "Hello World",
        20,
    )

    assert text == "Hello World"
    assert truncated is False


def test_truncate_text_exceeds_limit():
    text, truncated = truncate_text(
        "Hello World",
        5,
    )

    assert text == "Hello"
    assert truncated is True


def test_build_diagnosis_prompt_success():
    context = make_context()

    result = build_diagnosis_prompt(context)

    assert result["system_prompt"]
    assert result["user_prompt"]

    assert "CodeFix-Agent" in result["user_prompt"]
    assert "app/sample.py" in result["user_prompt"]
    assert "target" in result["user_prompt"]

    metadata = result["metadata"]

    assert metadata["included_symbol_count"] == 1
    assert metadata["included_file_count"] == 1
    assert metadata["input_char_count"] == len(
        result["user_prompt"]
    )


def test_build_diagnosis_prompt_respects_max_chars():
    context = make_context()

    result = build_diagnosis_prompt(
        context,
        max_chars=1000,
    )

    assert len(result["user_prompt"]) <= 1000


def test_build_diagnosis_prompt_rejects_small_max_chars():
    with pytest.raises(ValueError):
        build_diagnosis_prompt(
            make_context(),
            max_chars=999,
        )


@pytest.mark.parametrize(
    "parameter",
    [
        "max_files",
        "max_symbols",
        "max_related_definitions",
        "max_diff_chars_per_file",
        "max_source_chars",
    ],
)
def test_build_diagnosis_prompt_rejects_invalid_limits(
    parameter,
):
    with pytest.raises(ValueError):
        build_diagnosis_prompt(
            make_context(),
            **{parameter: 0},
        )


def test_build_diagnosis_prompt_repository_change_mode():
    """测试仓库变更诊断模式的提示词。"""

    result = build_diagnosis_prompt(
        make_context(),
    )

    system_prompt = result["system_prompt"]
    user_prompt = result["user_prompt"]

    assert "当前诊断模式：仓库变更诊断" in system_prompt

    assert "能够合理判断问题" in system_prompt
    assert "由本次修改引入时" in system_prompt
    assert "不要将原有代码中的问题误判为本次修改引入的问题" in system_prompt

    assert "判断本次修改是否引入了新的 Bug" in user_prompt

    assert "当前诊断模式：问题驱动诊断" not in system_prompt


def test_build_diagnosis_prompt_problem_driven_mode():
    """测试问题驱动诊断模式的提示词。"""

    result = build_diagnosis_prompt(
        make_context(),
        problem_context=make_problem_context(),
    )

    system_prompt = result["system_prompt"]
    user_prompt = result["user_prompt"]

    assert "当前诊断模式：问题驱动诊断" in system_prompt

    assert (
        "可以报告在本次 Git 修改之前就已经存在的 Bug"
        in system_prompt
    )

    # 验证用户问题确实进入 Prompt
    assert "登录成功后仍然显示未登录" in user_prompt

    # 验证候选函数进入 Prompt
    assert "login_user" in user_prompt

    # 验证关联函数进入 Prompt
    assert "verify_token" in user_prompt

    # 验证两种诊断模式隔离
    assert (
        "当前诊断模式：仓库变更诊断"
        not in system_prompt
    )


def test_build_diagnosis_prompt_empty_problem_context():
    """测试空问题上下文仍然进入问题驱动诊断模式。"""

    result = build_diagnosis_prompt(
        make_context(),
        problem_context={},
    )

    assert "当前诊断模式：问题驱动诊断" in (
        result["system_prompt"]
    )

    assert "当前诊断模式：仓库变更诊断" not in (
        result["system_prompt"]
    )


def test_build_diagnosis_prompt_modes_are_isolated():
    """测试两种诊断模式不会混入对方的专属指令。"""

    repository_result = build_diagnosis_prompt(
        make_context(),
    )

    problem_result = build_diagnosis_prompt(
        make_context(),
        problem_context={
            "description": "函数运行结果异常"
        },
    )

    repository_system = repository_result["system_prompt"]
    problem_system = problem_result["system_prompt"]

    # 仓库变更模式
    assert "重点分析本次 Git 修改涉及的代码" in (
        repository_system
    )

    assert "可以报告在本次 Git 修改之前就已经存在的 Bug" not in (
        repository_system
    )

    # 问题驱动模式
    assert "以用户描述的问题为主要分析目标" in (
        problem_system
    )

    assert "只有能够确认由本次修改引入的问题" not in (
        problem_system
    )

def test_problem_driven_prompt_works_without_git_diff():
    """测试没有 Git 修改时仍然可以使用检索结果。"""

    context = make_context()

    # 模拟仓库没有 Git 变更
    context["files"][0]["diff"] = ""
    context["files"][0]["symbols"] = []

    result = build_diagnosis_prompt(
        context,
        problem_context=make_problem_context(),
    )

    user_prompt = result["user_prompt"]
    metadata = result["metadata"]

    # 问题描述必须保留
    assert "登录成功后仍然显示未登录" in user_prompt

    # 候选函数必须保留
    assert "login_user" in user_prompt

    # 上下游关联函数必须保留
    assert "verify_token" in user_prompt

    # 不应该依赖 Git 变更符号
    assert metadata["included_symbol_count"] == 0

def test_problem_candidates_are_sorted_by_score():
    """测试候选函数按照相关度评分降序排列。"""

    problem_context = make_problem_context()

    template = problem_context["retrieval"][
        "candidate_functions"
    ][0]

    candidates = []

    for name, score in [
        ("candidate_low", 1.0),
        ("candidate_high", 10.0),
        ("candidate_mid", 5.0),
    ]:
        candidates.append({
            **template,
            "name": name,
            "qualified_name": name,
            "score": score,
            "source": f"def {name}():\n    pass",
        })

    problem_context["retrieval"][
        "candidate_functions"
    ] = candidates

    result = build_diagnosis_prompt(
        make_context(),
        problem_context=problem_context,
    )

    prompt = result["user_prompt"]

    high_index = prompt.index("candidate_high")
    mid_index = prompt.index("candidate_mid")
    low_index = prompt.index("candidate_low")

    assert high_index < mid_index < low_index

def test_problem_candidate_limit_and_omitted_count():
    """测试候选函数数量限制及省略数量统计。"""

    problem_context = make_problem_context()

    template = problem_context["retrieval"][
        "candidate_functions"
    ][0]

    candidates = []

    for index in range(10):
        candidates.append({
            **template,
            "name": f"candidate_{index}",
            "qualified_name": f"Service.candidate_{index}",
            "score": float(10 - index),
            "source": (
                f"def candidate_{index}():\n"
                "    return True"
            ),
        })

    problem_context["retrieval"][
        "candidate_functions"
    ] = candidates

    result = build_diagnosis_prompt(
        make_context(),
        problem_context=problem_context,
    )

    metadata = result["metadata"]["problem_retrieval"]

    assert metadata["candidate_function_count"] == 10

    assert (
        metadata["included_candidate_function_count"] == 8
    )

    assert (
        metadata["omitted_candidate_function_count"] == 2
    )

def test_problem_candidate_source_truncation():
    """测试过长的候选函数源码是否正确截断。"""

    problem_context = make_problem_context()

    candidate = problem_context["retrieval"][
        "candidate_functions"
    ][0]

    candidate["source"] = (
        "def long_function():\n"
        + "    value = 1\n" * 150
        + "    return value"
    )

    result = build_diagnosis_prompt(
        make_context(),
        problem_context=problem_context,
    )

    metadata = result["metadata"]["problem_retrieval"]

    assert (
        metadata["candidate_source_truncated_count"] == 1
    )

    assert "内容已截断" in result["user_prompt"]


def test_rank_problem_related_functions():
    """测试关联函数按照候选函数相关度排序。"""

    from app.services.prompt_builder import (
        _rank_problem_related_functions,
    )

    candidates = [
        {
            "name": "login",
            "qualified_name": "AuthService.login",
            "score": 10,
        },
        {
            "name": "validate",
            "qualified_name": "TokenService.validate",
            "score": 8,
        },
        {
            "name": "get_user",
            "qualified_name": "UserService.get_user",
            "score": 5,
        },
    ]

    related = [
        {
            "name": "helper_a",
            "related_to": ["UserService.get_user"],
            "relations": ["caller"],
            "source": "def helper_a(): pass",
        },
        {
            "name": "helper_b",
            "related_to": ["AuthService.login"],
            "relations": ["callee"],
            "source": "def helper_b(): pass",
        },
        {
            "name": "helper_c",
            "related_to": [
                "AuthService.login",
                "TokenService.validate",
            ],
            "relations": ["caller", "callee"],
            "source": "def helper_c(): pass",
        },
        {
            "name": "helper_d",
            "related_to": ["TokenService.validate"],
            "relations": ["caller"],
            "source": "def helper_d(): pass",
        },
    ]

    result = _rank_problem_related_functions(
        candidates,
        related,
    )

    assert [
        item["name"]
        for item in result
    ] == [
        "helper_c",
        "helper_b",
        "helper_d",
        "helper_a",
    ]


def test_rank_problem_related_functions_unmatched_last():
    """测试没有匹配候选函数的关联函数排在后面。"""

    from app.services.prompt_builder import (
        _rank_problem_related_functions,
    )

    candidates = [
        {
            "name": "target",
            "qualified_name": "Service.target",
            "score": 10,
        }
    ]

    related = [
        {
            "name": "unmatched",
            "related_to": ["Other.function"],
            "relations": ["caller"],
            "source": "def unmatched(): pass",
        },
        {
            "name": "matched",
            "related_to": ["Service.target"],
            "relations": ["callee"],
            "source": "def matched(): pass",
        },
    ]

    result = _rank_problem_related_functions(
        candidates,
        related,
    )

    assert [
        item["name"]
        for item in result
    ] == [
        "matched",
        "unmatched",
    ]


def test_prompt_budget_summary_is_consistent():
    """验证 Prompt 预算统计数据的一致性。"""

    result = build_diagnosis_prompt(
        make_context(),
    )

    user_prompt = result["user_prompt"]
    budget = result["metadata"]["budget_summary"]

    # 1. 总字符数与实际 Prompt 一致
    assert budget["total_prompt_chars"] == len(user_prompt)

    # 2. 前缀与正文字符数之和等于总长度
    assert (
        budget["prefix_chars"]
        + budget["section_chars"]
        == budget["total_prompt_chars"]
    )

    # 3. 剩余预算计算正确
    assert budget["remaining_chars"] == max(
        0,
        budget["max_chars"] - len(user_prompt),
    )

    # 4. 所有分组的实际使用量之和等于正文长度
    groups = budget["groups"]

    assert sum(
        group["used_chars"]
        for group in groups.values()
    ) == budget["section_chars"]

    # 5. 分组统计与总体统计一致
    for key in (
        "fully_included_count",
        "truncated_count",
        "omitted_count",
    ):
        assert budget["totals"][key] == sum(
            group[key]
            for group in groups.values()
        )

def test_problem_prompt_budget_summary_is_consistent():
    """验证问题驱动模式下 Prompt 预算统计的一致性。"""

    result = build_diagnosis_prompt(
        make_context(),
        problem_context=make_problem_context(),
    )

    user_prompt = result["user_prompt"]
    budget = result["metadata"]["budget_summary"]

    # 1. 总字符数与实际 Prompt 一致
    assert budget["total_prompt_chars"] == len(user_prompt)

    # 2. 前缀与正文字符数之和等于总长度
    assert (
        budget["prefix_chars"]
        + budget["section_chars"]
        == budget["total_prompt_chars"]
    )

    # 3. 总长度不能超过预算
    assert budget["total_prompt_chars"] <= budget["max_chars"]

    # 4. 剩余预算计算正确
    assert budget["remaining_chars"] == max(
        0,
        budget["max_chars"] - len(user_prompt),
    )

    # 5. 各分组实际使用量之和等于正文长度
    groups = budget["groups"]

    assert sum(
        group["used_chars"]
        for group in groups.values()
    ) == budget["section_chars"]

    # 6. 问题驱动模式必须包含对应的预算分组
    assert "candidates" in groups
    assert "related" in groups
    assert "changes" in groups
    assert "supplemental" in groups

    # 7. 分组统计与总体统计一致
    for key in (
        "fully_included_count",
        "truncated_count",
        "omitted_count",
    ):
        assert budget["totals"][key] == sum(
            group[key]
            for group in groups.values()
        )

    # 8. 候选函数和关联函数应当正常纳入
    retrieval = result["metadata"]["problem_retrieval"]

    assert retrieval["included_candidate_function_count"] == 1
    assert retrieval["included_related_function_count"] == 1


def test_problem_prompt_budget_omissions_are_consistent():
    """验证预算不足时，候选函数和关联函数的遗漏统计准确。"""

    problem_context = make_problem_context()

    retrieval = problem_context["retrieval"]

    # 构造 8 个候选函数
    candidate_template = retrieval["candidate_functions"][0]

    candidate_functions = []

    for index in range(8):
        item = dict(candidate_template)

        item.update({
            "name": f"candidate_{index}",
            "qualified_name": f"AuthService.candidate_{index}",
            "lineno": 10 + index * 20,
            "source": (
                f"def candidate_{index}():\n"
                + "\n".join(
                    f"    value_{line} = {line}"
                    for line in range(150)
                )
                + "\n    return value_149"
            ),
        })

        candidate_functions.append(item)

    retrieval["candidate_functions"] = candidate_functions

    # 构造 8 个关联函数
    related_template = retrieval["related_functions"][0]

    related_functions = []

    for index in range(8):
        item = dict(related_template)

        item.update({
            "name": f"related_{index}",
            "qualified_name": f"AuthService.related_{index}",
            "lineno": 200 + index * 20,
            "related_to": [
                candidate_functions[index]["qualified_name"]
            ],
            "source": (
                f"def related_{index}():\n"
                + "\n".join(
                    f"    result_{line} = {line}"
                    for line in range(120)
                )
                + "\n    return result_119"
            ),
        })

        related_functions.append(item)

    retrieval["related_functions"] = related_functions

    # 使用较小预算，触发真实的分组预算限制
    result = build_diagnosis_prompt(
        make_context(),
        max_chars=1500,
        problem_context=problem_context,
    )

    metadata = result["metadata"]

    problem_stats = metadata["problem_retrieval"]
    budget = metadata["budget_summary"]
    groups = budget["groups"]

    # 1. 确认两个分组都发生了预算遗漏
    candidate_included = (
        problem_stats["included_candidate_function_count"]
    )

    candidate_omitted = (
        problem_stats["omitted_candidate_function_count"]
    )

    related_included = (
        problem_stats["included_related_function_count"]
    )

    related_omitted = (
        problem_stats["omitted_related_function_count"]
    )

    assert candidate_included > 0
    assert candidate_omitted > 0

    assert related_included > 0
    assert related_omitted > 0

    # 2. 候选函数纳入数量和遗漏数量必须一致
    assert candidate_included + candidate_omitted == 8

    # 3. 关联函数纳入数量和遗漏数量必须一致
    assert related_included + related_omitted == 8

    # 4. 分组遗漏统计必须与实际遗漏数量一致
    assert (
        groups["candidates"]["omitted_count"]
        == candidate_omitted
    )

    assert (
        groups["related"]["omitted_count"]
        == related_omitted
    )

    # 5. 全部分组的遗漏数量之和必须等于总遗漏数量
    total_group_omitted = sum(
        group["omitted_count"]
        for group in groups.values()
    )

    assert (
        budget["totals"]["omitted_count"]
        == total_group_omitted
    )

    assert (
        metadata["omitted_section_count"]
        == total_group_omitted
    )

    # 6. Prompt 长度必须符合总预算
    assert len(result["user_prompt"]) <= 1500

    assert (
        budget["total_prompt_chars"]
        == len(result["user_prompt"])
    )
