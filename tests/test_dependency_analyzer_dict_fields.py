import ast

from app.services.dependency_analyzer import (
    _collect_function_return_types,
    _collect_variable_types,
    _infer_expression_type,
    _infer_iterable_item_type,
)


def test_nested_dict_list_element_inference():
    source = """
def example():
    result = {
        "call_sites": [
            {"call_name": "foo"}
        ]
    }

    call_sites = result["call_sites"]

    for call in call_sites:
        value = call.get("call_name")
"""

    tree = ast.parse(source)
    function = tree.body[0]

    call_variable_types = {}

    types = _collect_variable_types(
        function.body,
        function.args,
        call_variable_types=call_variable_types,
    )

    # 验证字典及列表的嵌套类型
    assert types.get("result") == "dict"
    assert types.get("result{}") == "list"
    assert types.get("result{}[]") == "dict"

    # 验证字典下标访问
    assert types.get("call_sites") == "list"
    assert types.get("call_sites[]") == "dict"

    call_node = next(
        node
        for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
    )

    # 验证调用发生时的循环变量类型
    snapshot = call_variable_types[id(call_node)]

    assert snapshot.get("call") == "dict"


def test_function_return_dict_field_inference():
    source = """
def build_result():
    return {
        "call_sites": [
            {"call_name": "foo"}
        ]
    }

def example():
    result = build_result()

    for call in result["call_sites"]:
        value = call.get("call_name")
"""

    tree = ast.parse(source)

    # 收集函数返回类型
    function_return_types, function_return_item_types = (
        _collect_function_return_types(tree)
    )

    example_function = tree.body[1]

    call_variable_types = {}

    # 分析调用函数中的变量类型
    types = _collect_variable_types(
        example_function.body,
        example_function.args,
        function_return_types=function_return_types,
        function_return_item_types=function_return_item_types,
        call_variable_types=call_variable_types,
    )

    # 验证函数返回字典的类型
    assert types.get("result") == "dict"

    # 验证字典 Value 类型
    assert types.get("result{}") == "list"

    # 验证列表元素类型
    assert types.get("result{}[]") == "dict"

    # 找到 call.get() 调用
    get_node = next(
        node
        for node in ast.walk(example_function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
    )

    # 验证调用发生时循环变量的类型
    snapshot = call_variable_types.get(
        id(get_node),
        {},
    )

    assert snapshot.get("call") == "dict"


def test_list_append_mixed_types_do_not_restore_single_item_type():
    source = """
def example():
    items = []

    items.append(1)
    items.append("hello")
    items.append(2)
"""

    tree = ast.parse(source)
    function = tree.body[0]

    types = _collect_variable_types(
        function.body,
        function.args,
    )

    assert types.get("items") == "list"

    # 混合类型列表不能被错误推断为单一类型
    assert types.get("items[]") == "Any"

def test_list_extend_mixed_types_do_not_infer_single_item_type():
    source = """
def example():
    items = []

    items.extend([1, "hello"])
"""

    tree = ast.parse(source)
    function = tree.body[0]

    types = _collect_variable_types(
        function.body,
        function.args,
    )

    assert types.get("items") == "list"
    assert types.get("items[]") == "Any"