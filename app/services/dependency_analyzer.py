import ast
import builtins
import os
from collections import defaultdict
from importlib.util import resolve_name
from pathlib import Path

from dataclasses import dataclass
from contextvars import ContextVar
from functools import wraps

EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    "build",
    "dist",
    "target",
    ".next",
    ".nuxt",
    ".tox",
    "coverage",
}



def get_call_name(node: ast.AST) -> str | None:
    """提取函数调用名称，使用迭代方式避免递归深度限制。"""

    parts = []

    while True:
        if isinstance(node, ast.Name):
            parts.append(node.id)
            break

        if isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
            continue

        if isinstance(node, ast.Call):
            node = node.func
            continue

        if parts:
            break

        return None

    return ".".join(reversed(parts))




def get_root_name(node: ast.AST) -> str | None:
    """提取属性调用最左侧的变量或模块名称。"""

    while True:
        if isinstance(node, ast.Attribute):
            node = node.value
        elif isinstance(node, ast.Call):
            node = node.func
        elif isinstance(node, ast.Subscript):
            node = node.value
        else:
            break

    return node.id if isinstance(node, ast.Name) else None

_MAX_ANNOTATION_RECURSION_DEPTH = 100


def _annotation_type_name(
    node: ast.AST | None,
    *,
    _depth: int = 0,
) -> str | None:
    """从常见类型注解中提取类型名称，并限制递归深度。"""

    if (
        node is None
        or _depth >= _MAX_ANNOTATION_RECURSION_DEPTH
    ):
        return None

    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        return get_call_name(node)

    if isinstance(node, ast.Subscript):
        base_name = get_call_name(node.value) or ""
        short_name = base_name.rsplit(".", 1)[-1]

        if short_name in {"Optional", "Union", "Annotated"}:
            items = (
                node.slice.elts
                if isinstance(node.slice, ast.Tuple)
                else [node.slice]
            )

            for item in items:
                item_name = _annotation_type_name(
                    item,
                    _depth=_depth + 1,
                )

                if item_name not in {None, "None", "NoneType"}:
                    return item_name

            return None

        base_type = _annotation_type_name(
            node.value,
            _depth=_depth + 1,
        )

        aliases = {
            "List": "list",
            "Dict": "dict",
            "Set": "set",
            "Tuple": "tuple",
        }

        return aliases.get(base_type, base_type)

    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left_name = _annotation_type_name(
            node.left,
            _depth=_depth + 1,
        )

        if left_name not in {None, "None", "NoneType"}:
            return left_name

        return _annotation_type_name(
            node.right,
            _depth=_depth + 1,
        )

    return None


PATH_TYPE_NAMES = {
    "Path",
    "PurePath",
    "PosixPath",
    "WindowsPath",
}

KNOWN_SESSION_FACTORIES = {
    "SessionLocal": "Session",
    "AsyncSessionLocal": "AsyncSession",
}

# 已知工厂函数及外部 API 的返回类型
KNOWN_FACTORY_RETURN_TYPES = {
    # SQLAlchemy
    "select": "Select",

    # subprocess
    "subprocess.run": "CompletedProcess",

    # JSON
    "json.JSONDecoder": "JSONDecoder",

    # 正则表达式
    "re.findall": "list",
}


# 已知外部对象的属性类型
KNOWN_ATTRIBUTE_TYPES = {

    # subprocess.CompletedProcess
    ("CompletedProcessText", "stdout"): "str",
    ("CompletedProcessText", "stderr"): "str",

    ("CompletedProcessBytes", "stdout"): "bytes",
    ("CompletedProcessBytes", "stderr"): "bytes",

    # OpenAI SDK
    ("OpenAI", "chat"): "OpenAIChat",
    ("OpenAIChat", "completions"): "OpenAICompletions",

    # OpenAI ChatCompletion
    ("ChatCompletion", "choices"): "list",
    ("ChatCompletionChoice", "message"): "ChatCompletionMessage",
    ("ChatCompletionMessage", "content"): "str",
}


# 已知外部容器属性的元素类型
KNOWN_ATTRIBUTE_ITEM_TYPES = {
    ("ChatCompletion", "choices"): "ChatCompletionChoice",
}

CALL_RETURN_TYPES = {
    ("Path", "resolve"): "Path",
    ("Path", "absolute"): "Path",
    ("Path", "expanduser"): "Path",
    ("Path", "joinpath"): "Path",
    ("Path", "with_name"): "Path",
    ("Path", "with_suffix"): "Path",
    ("Path", "read_text"): "str",
    ("Path", "read_bytes"): "bytes",
    # SQLAlchemy Session
    ("Session", "scalars"): "ScalarResult",
    ("ScalarResult", "all"): "list",

# OpenAI SDK
("OpenAICompletions", "create"): "ChatCompletion",

    ("Pattern", "match"): "Match",
    ("Pattern", "search"): "Match",
    ("Pattern", "fullmatch"): "Match",

    ("str", "split"): "list",
    ("str", "splitlines"): "list",
    ("str", "partition"): "tuple",
    ("str", "rpartition"): "tuple",
    # 字符串方法
    ("str", "strip"): "str",
    ("str", "rstrip"): "str",
    ("str", "lstrip"): "str",
    ("str", "replace"): "str",
    ("str", "lower"): "str",
    ("str", "upper"): "str",
    ("str", "casefold"): "str",

    # SQLAlchemy Select
    ("Select", "where"): "Select",
    ("Select", "filter"): "Select",
    ("Select", "filter_by"): "Select",
    ("Select", "order_by"): "Select",
    ("Select", "offset"): "Select",
    ("Select", "limit"): "Select",

    # JSONDecoder
    ("JSONDecoder", "raw_decode"): "tuple",

    # Pydantic ValidationError
    ("ValidationError", "errors"): "list",

    # OpenAI SDK
    ("OpenAICompletions", "create"): "ChatCompletion",

}

# 已知外部对象的方法（不依赖返回值类型）
KNOWN_EXTERNAL_METHODS = {
    "MonkeyPatch": {
        "setattr",
        "delattr",
        "setitem",
        "delitem",
        "syspath_prepend",
        "chdir",
        "undo",
    },
}


# 补充 SQLAlchemy ScalarResult 方法
KNOWN_EXTERNAL_METHODS.setdefault(
    "ScalarResult", set()
).update({
    "all",
    "first",
})

# 补充 Python logging.Logger 方法
KNOWN_EXTERNAL_METHODS.setdefault(
    "Logger", set()
).update({
    "debug",
    "info",
    "warning",
    "error",
    "exception",
    "critical",
    "log",
})

# 识别 logging.getLogger() 的返回类型
KNOWN_FACTORY_RETURN_TYPES.setdefault(
    "logging.getLogger",
    "Logger",
)



# 已知外部对象属性中的列表元素类型
KNOWN_ATTRIBUTE_ITEM_TYPES = {
    ("ChatCompletion", "choices"): "ChatCompletionChoice",
}


def _annotation_element_type_name(
    node: ast.AST | None,
    *,
    _depth: int = 0,
) -> str | None:
    """提取容器类型注解中的元素类型，并限制递归深度。"""

    if (
        node is None
        or _depth >= _MAX_ANNOTATION_RECURSION_DEPTH
        or not isinstance(node, ast.Subscript)
    ):
        return None

    base_name = _annotation_type_name(
        node.value,
        _depth=_depth + 1,
    )

    if base_name in {"Optional", "Union", "Annotated"}:
        items = (
            node.slice.elts
            if isinstance(node.slice, ast.Tuple)
            else [node.slice]
        )

        for item in items:
            result = _annotation_element_type_name(
                item,
                _depth=_depth + 1,
            )

            if result:
                return result

        return None

    if base_name in {
        "list", "List",
        "set", "Set",
        "tuple", "Tuple",
        "Sequence", "Iterable",
        "Iterator", "Generator",
    }:
        item_node = node.slice

        if isinstance(item_node, ast.Tuple):
            if not item_node.elts:
                return None

            item_node = item_node.elts[0]

        return _annotation_type_name(
            item_node,
            _depth=_depth + 1,
        )

    if base_name in {"dict", "Dict", "Mapping"}:
        if isinstance(node.slice, ast.Tuple) and node.slice.elts:
            return _annotation_type_name(
                node.slice.elts[0],
                _depth=_depth + 1,
            )

    return None


def _annotation_dict_value_type_name(
    node: ast.AST | None,
) -> str | None:
    """提取字典类型注解中的 Value 类型。"""

    if isinstance(node, ast.BinOp) and isinstance(
        node.op, ast.BitOr
    ):
        return (
            _annotation_dict_value_type_name(node.left)
            or _annotation_dict_value_type_name(node.right)
        )

    if not isinstance(node, ast.Subscript):
        return None

    base_name = _annotation_type_name(node.value)

    if base_name in {"Optional", "Union", "Annotated"}:
        items = (
            node.slice.elts
            if isinstance(node.slice, ast.Tuple)
            else [node.slice]
        )

        for item in items:
            result = _annotation_dict_value_type_name(item)
            if result:
                return result

        return None

    if base_name in {
        "dict",
        "Dict",
        "Mapping",
        "MutableMapping",
        "DefaultDict",
    }:
        if (
            isinstance(node.slice, ast.Tuple)
            and len(node.slice.elts) >= 2
        ):
            return _annotation_type_name(
                node.slice.elts[1]
            )

    return None



BUILTIN_CONSTRUCTOR_TYPES = {
    "bool": "bool",
    "bytes": "bytes",
    "bytearray": "bytearray",
    "complex": "complex",
    "dict": "dict",
    "defaultdict": "dict",
    "float": "float",
    "frozenset": "frozenset",
    "int": "int",
    "list": "list",
    "object": "object",
    "set": "set",
    "str": "str",
    "tuple": "tuple",
    "type": "type",
}

# pytest 常见内置 Fixture 类型
KNOWN_FIXTURE_TYPES = {
    "tmp_path": "Path",
    "tmp_path_factory": "TempPathFactory",
    "monkeypatch": "MonkeyPatch",
    "caplog": "LogCaptureFixture",
    "capsys": "CaptureFixture",
    "capfd": "CaptureFixture",

    # SQLAlchemy
    "db_session": "Session",
}


def _infer_subprocess_result_type(
    node: ast.Call,
) -> str:
    """根据 subprocess.run 参数推断输出类型。"""

    text_mode = None
    universal_newlines = None
    encoding_mode = None
    errors_mode = None

    for keyword in node.keywords:

        if keyword.arg in {"text", "universal_newlines"}:

            if (
                isinstance(keyword.value, ast.Constant)
                and isinstance(keyword.value.value, bool)
            ):
                value = keyword.value.value
            else:
                value = None

            if keyword.arg == "text":
                text_mode = value
            else:
                universal_newlines = value

        elif keyword.arg == "encoding":

            if isinstance(keyword.value, ast.Constant):
                encoding_mode = (
                    keyword.value.value is not None
                )
            else:
                encoding_mode = None

        elif keyword.arg == "errors":

            if isinstance(keyword.value, ast.Constant):
                errors_mode = (
                    keyword.value.value is not None
                )
            else:
                errors_mode = None

    has_unknown_kwargs = any(
        keyword.arg is None
        for keyword in node.keywords
    )

    # 明确启用文本模式
    if (
        text_mode is True
        or universal_newlines is True
        or encoding_mode is True
        or errors_mode is True
    ):
        return "CompletedProcessText"

    if has_unknown_kwargs:
        return "CompletedProcess"

    # 检查是否存在无法确定的参数
    if (
        text_mode is None
        and any(k.arg == "text" for k in node.keywords)
    ):
        return "CompletedProcess"

    if (
        universal_newlines is None
        and any(
            k.arg == "universal_newlines"
            for k in node.keywords
        )
    ):
        return "CompletedProcess"

    if (
        encoding_mode is None
        and any(k.arg == "encoding" for k in node.keywords)
    ):
        return "CompletedProcess"

    if (
        errors_mode is None
        and any(k.arg == "errors" for k in node.keywords)
    ):
        return "CompletedProcess"

    return "CompletedProcessBytes"


# 类型推断最大递归深度
_MAX_TYPE_INFERENCE_RECURSION_DEPTH = 100

# 使用 ContextVar 保存当前执行上下文的递归深度
_TYPE_INFERENCE_RECURSION_DEPTH = ContextVar(
    "type_inference_recursion_depth",
    default=0,
)


def _guard_type_inference_recursion(function):
    """统一限制类型推断函数之间的递归深度。"""

    @wraps(function)
    def wrapper(*args, **kwargs):
        current_depth = _TYPE_INFERENCE_RECURSION_DEPTH.get()

        if current_depth >= _MAX_TYPE_INFERENCE_RECURSION_DEPTH:
            return None

        token = _TYPE_INFERENCE_RECURSION_DEPTH.set(
            current_depth + 1
        )

        try:
            return function(*args, **kwargs)
        finally:
            _TYPE_INFERENCE_RECURSION_DEPTH.reset(token)

    return wrapper


@_guard_type_inference_recursion
def _infer_expression_type(
    node: ast.AST | None,
    variable_types: dict[str, str] | None = None,
    function_return_types: dict[str, str] | None = None,
    class_field_types: dict[str, dict[str, str]] | None = None,
) -> str | None:
    """根据表达式推断变量类型，避免把普通函数名误当成返回类型。"""

    if node is None:
        return None

    variable_types = variable_types or {}
    function_return_types = function_return_types or {}
    class_field_types = class_field_types or {}

    if isinstance(node, ast.Name):
        return variable_types.get(node.id)

    if isinstance(node, ast.Attribute):
        attribute_name = get_call_name(node)

        if attribute_name in variable_types:
            return variable_types[attribute_name]

        receiver_type = _infer_expression_type(
            node.value,
            variable_types,
            function_return_types,
            class_field_types,
        )

        if receiver_type is None:
            receiver_type = variable_types.get(
                get_call_name(node.value)
            )

        if receiver_type:
            receiver_short_name = receiver_type.rsplit(".", 1)[-1]

            known_attribute_type = KNOWN_ATTRIBUTE_TYPES.get(
                (receiver_short_name, node.attr)
            )

            if known_attribute_type:
                return known_attribute_type

            fields = class_field_types.get(
                receiver_short_name,
                {},
            )

            return fields.get(node.attr)

        return None

    if isinstance(node, ast.Subscript):
        # 1. 处理 TypedDict 字段访问
        if (
            isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)
        ):
            container_type = _infer_expression_type(
                node.value,
                variable_types,
                function_return_types,
                class_field_types,
            )

            if container_type:
                fields = class_field_types.get(
                    container_type.rsplit(".", 1)[-1],
                    {},
                )

                field_type = fields.get(node.slice.value)

                if field_type:
                    return field_type

        # 2. 处理外部对象属性中的列表元素
        if isinstance(node.value, ast.Attribute):
            item_type = _infer_iterable_item_type(
                node.value,
                variable_types,
                function_return_types,
                class_field_types=class_field_types,
            )

            if item_type:
                return item_type

        # 2. 处理普通字典及嵌套字典下标访问
        root_name = get_root_name(node)
        subscript_depth = 0
        current = node.value

        while isinstance(current, ast.Subscript):
            subscript_depth += 1
            current = current.value

        if root_name:
            dict_value_type = variable_types.get(
                f"{root_name}" + "{}" * (subscript_depth + 1)
            )

            if dict_value_type:
                return dict_value_type

        # 3. 处理列表、元组等容器下标访问
        root_name = get_root_name(node)

        if root_name:
            return variable_types.get(
                f"{root_name}[]"
            )

        return None

    # 函数调用
    if isinstance(node, ast.Call):

        # 普通函数、类构造器或工厂函数
        if isinstance(node.func, ast.Name):
            function_name = node.func.id

            if function_name in KNOWN_SESSION_FACTORIES:
                return KNOWN_SESSION_FACTORIES[function_name]

            # 识别已知工厂函数
            if function_name in KNOWN_FACTORY_RETURN_TYPES:
                return KNOWN_FACTORY_RETURN_TYPES[function_name]

            if function_name in {
                "sessionmaker",
                "async_sessionmaker",
            }:
                return "sessionmaker_factory"

            # 调用已经识别的 Session 工厂变量
            callee_type = variable_types.get(function_name)

            if callee_type == "sessionmaker_factory":
                if function_name == "AsyncSessionLocal":
                    return "AsyncSession"

                return "Session"

            if function_name in BUILTIN_CONSTRUCTOR_TYPES:
                return BUILTIN_CONSTRUCTOR_TYPES[function_name]

            # 优先使用函数返回值注解或静态推断结果
            if function_name in function_return_types:
                return function_return_types[function_name]

            # 支持以下划线开头的私有类
            class_name = function_name.lstrip("_")

            if class_name[:1].isupper():
                return function_name

            return None

        # 属性方法调用
        if isinstance(node.func, ast.Attribute):
            function_name = get_call_name(node.func)

            if function_name == "subprocess.run":
                return _infer_subprocess_result_type(node)

            if function_name in KNOWN_FACTORY_RETURN_TYPES:
                return KNOWN_FACTORY_RETURN_TYPES[function_name]

            # 环境变量读取，优先根据默认值推断返回类型
            if (
                function_name == "os.getenv"
                and len(node.args) >= 2
            ):
                return _infer_expression_type(
                    node.args[1],
                    variable_types,
                    function_return_types,
                    class_field_types,
                )

            if function_name in function_return_types:
                return function_return_types[function_name]

            # 正则表达式编译
            if function_name == "re.compile":
                return "Pattern"

            receiver_type = _infer_expression_type(
                node.func.value,
                variable_types,
                function_return_types,
                class_field_types,
            )

            if receiver_type is None:
                receiver_name = get_call_name(node.func.value)
                receiver_type = variable_types.get(receiver_name)

            # 字典 get() 方法的返回类型推断
            if node.func.attr == "get":

                # 1. 优先根据 TypedDict 字段注解推断
                if (
                        receiver_type
                        and node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                ):
                    fields = class_field_types.get(
                        receiver_type.rsplit(".", 1)[-1],
                        {},
                    )

                    field_type = fields.get(
                        node.args[0].value
                    )

                    if field_type:
                        return field_type

                # 2. 普通字典：根据已记录的 Value 类型推断
                dict_value_type = _infer_dict_value_type(
                    node.func.value,
                    variable_types,
                    function_return_types,
                    class_field_types,
                    depth=1,
                )

                if dict_value_type:
                    return dict_value_type

                # 3. 无法推断时，根据默认值推断
                default_node = (
                    node.args[1]
                    if len(node.args) >= 2
                    else None
                )

                if default_node is not None:
                    return _infer_expression_type(
                        default_node,
                        variable_types,
                        function_return_types,
                        class_field_types,
                    )

                return None

            return CALL_RETURN_TYPES.get(
                (receiver_type, node.func.attr)
            )

        return None

    # 容器
    if isinstance(node, ast.List):
        return "list"

    if isinstance(node, ast.Dict):
        return "dict"

    if isinstance(node, ast.Set):
        return "set"

    if isinstance(node, ast.Tuple):
        return "tuple"

    if isinstance(node, (ast.ListComp, ast.GeneratorExp)):
        return (
            "list"
            if isinstance(node, ast.ListComp)
            else "generator"
        )

    if isinstance(node, ast.DictComp):
        return "dict"

    if isinstance(node, ast.SetComp):
        return "set"

    # 字符串和数字
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return "bool"

        if isinstance(node.value, str):
            return "str"

        if isinstance(node.value, bytes):
            return "bytes"

        if isinstance(node.value, int):
            return "int"

        if isinstance(node.value, float):
            return "float"

    # pathlib.Path 的路径拼接
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Div):
            left_type = _infer_expression_type(
                node.left,
                variable_types,
                function_return_types,
                class_field_types,
            )

            if left_type is None:
                left_type = variable_types.get(
                    get_root_name(node.left)
                )

            if left_type in PATH_TYPE_NAMES:
                return left_type

        # 字符串拼接
        if isinstance(node.op, ast.Add):
            left_type = _infer_expression_type(
                node.left,
                variable_types,
                function_return_types,
                class_field_types,
            )
            right_type = _infer_expression_type(
                node.right,
                variable_types,
                function_return_types,
                class_field_types,
            )
            if left_type == right_type and left_type in {
                "str", "bytes", "list", "tuple",
            }:
                return left_type

    # 布尔表达式，例如 value or ""、value and default
    if isinstance(node, ast.BoolOp):
        inferred_types = []

        for value in node.values:
            value_type = _infer_expression_type(
                value,
                variable_types,
                function_return_types,
                class_field_types,
            )

            if value_type is None:
                if (
                    isinstance(value, ast.Constant)
                    and value.value is None
                ):
                    continue

                return None

            inferred_types.append(value_type)

        if (
            inferred_types
            and all(
                item == inferred_types[0]
                for item in inferred_types
            )
        ):
            return inferred_types[0]

        return None


    if isinstance(node, ast.IfExp):
        body_type = _infer_expression_type(
            node.body,
            variable_types,
            function_return_types,
            class_field_types,
        )

        else_type = _infer_expression_type(
            node.orelse,
            variable_types,
            function_return_types,
            class_field_types,
        )

        if body_type == else_type:
            return body_type

        return None


    if isinstance(node, ast.Await):
        return _infer_expression_type(
            node.value,
            variable_types,
            function_return_types,
            class_field_types,
        )

    # f-string
    if isinstance(node, ast.JoinedStr):
        return "str"

    return None


@_guard_type_inference_recursion
def _infer_iterable_item_type(
    node: ast.AST,
    variable_types: dict[str, str],
    function_return_types: dict[str, str] | None = None,
    function_return_item_types: dict[str, str] | None = None,
    class_field_types: dict[str, dict[str, str]] | None = None,
    class_field_item_types: dict[tuple[str, str], str] | None = None,
) -> str | None:
    """推断可迭代对象中的元素类型。"""

    function_return_types = function_return_types or {}
    function_return_item_types = function_return_item_types or {}
    class_field_types = class_field_types or {}
    class_field_item_types = class_field_item_types or {}


    # 推断列表、集合和生成器推导式的结果元素类型
    if isinstance(
        node,
        (ast.ListComp, ast.SetComp, ast.GeneratorExp),
    ):
        local_types = dict(variable_types)

        for generator in node.generators:
            item_type = _infer_iterable_item_type(
                generator.iter,
                local_types,
                function_return_types,
                function_return_item_types,
                class_field_types,
                class_field_item_types,
            )

            if isinstance(generator.target, ast.Name):
                target_name = generator.target.id

                local_types.pop(target_name, None)
                local_types.pop(
                    f"{target_name}[]",
                    None,
                )

                if item_type:
                    local_types[target_name] = item_type

        return _infer_expression_type(
            node.elt,
            local_types,
            function_return_types,
            class_field_types,
        )


    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute):
            receiver_type = _infer_expression_type(
                node.func.value,
                variable_types,
                function_return_types,
                class_field_types,
            )

            method_name = node.func.attr

            # 处理 TypedDict 的 get() 方法
            if (
                method_name == "get"
                and receiver_type
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                field_key = (
                    receiver_type.rsplit(".", 1)[-1],
                    node.args[0].value,
                )

                item_type = class_field_item_types.get(
                    field_key
                )

                if item_type:
                    return item_type

                # 根据默认容器推断元素类型
                default_node = (
                    node.args[1]
                    if len(node.args) >= 2
                    else None
                )

                if default_node is not None:
                    default_item_type = _infer_iterable_item_type(
                        default_node,
                        variable_types,
                        function_return_types,
                        function_return_item_types,
                        class_field_types,
                        class_field_item_types,
                    )

                    if default_item_type:
                        return default_item_type

            if (
                receiver_type == "str"
                and method_name in {"split", "splitlines"}
            ):
                return "str"

            if (
                receiver_type == "Pattern"
                and method_name == "finditer"
            ):
                return "Match"

            if (
                receiver_type == "dict"
                and method_name == "items"
            ):
                return "tuple"


        elif isinstance(node.func, ast.Name):
            function_name = node.func.id

            # sorted 和 reversed 不改变原可迭代对象的元素类型
            if (
                function_name in {"sorted", "reversed"}
                and node.args
            ):
                return _infer_iterable_item_type(
                    node.args[0],
                    variable_types,
                    function_return_types,
                    function_return_item_types,
                    class_field_types,
                    class_field_item_types,
                )

            item_type = function_return_item_types.get(
                function_name
            )

            if item_type:
                return item_type


    # 类字段中的容器元素类型，例如 diagnosis.findings: list[Finding]。
    if isinstance(node, ast.Attribute):
        receiver_type = _infer_expression_type(
            node.value,
            variable_types,
            function_return_types,
            class_field_types,
        )

        # 识别已知外部对象属性中的列表元素
        receiver_short_name = (
            receiver_type.rsplit(".", 1)[-1]
            if receiver_type
            else None
        )

        if receiver_short_name:
            known_item_type = KNOWN_ATTRIBUTE_ITEM_TYPES.get(
                (receiver_short_name, node.attr)
            )

            if known_item_type:
                return known_item_type

        # 保留原来的类字段容器类型推断
        if receiver_type:
            item_type = class_field_item_types.get(
                (
                    receiver_type.rsplit(".", 1)[-1],
                    node.attr,
                )
            )

            if item_type:
                return item_type

    # 列表、元组和字符串拼接
    if (
        isinstance(node, ast.BinOp)
        and isinstance(node.op, ast.Add)
    ):
        left_type = _infer_expression_type(
            node.left,
            variable_types,
            function_return_types,
            class_field_types,
        )

        right_type = _infer_expression_type(
            node.right,
            variable_types,
            function_return_types,
            class_field_types,
        )

        # 字符串拼接
        if left_type == right_type == "str":
            return "str"

        # 列表或元组拼接
        if (
            left_type == right_type
            and left_type in {"list", "tuple"}
        ):
            left_item_type = _infer_iterable_item_type(
                node.left,
                variable_types,
                function_return_types,
                function_return_item_types,
                class_field_types,
                class_field_item_types,
            )

            right_item_type = _infer_iterable_item_type(
                node.right,
                variable_types,
                function_return_types,
                function_return_item_types,
                class_field_types,
                class_field_item_types,
            )

            if (
                left_item_type is not None
                and left_item_type == right_item_type
            ):
                return left_item_type

    # 字典下标访问，例如 result["call_sites"]
    # 根据字典 Value 的容器元素类型推断列表元素
    if isinstance(node, ast.Subscript):

        root_name = get_root_name(node)

        subscript_depth = 0
        current = node

        while isinstance(current, ast.Subscript):
            subscript_depth += 1
            current = current.value

        if root_name:
            item_type = variable_types.get(
                f"{root_name}" + "{}" * subscript_depth + "[]"
            )

            if item_type:
                return item_type

    # 变量的容器元素类型
    root_name = get_root_name(node)

    if root_name:
        item_type = variable_types.get(f"{root_name}[]")
        if item_type:
            return item_type

    # 列表、元组、集合字面量
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        if not node.elts:
            return None

        item_types = [
            _infer_expression_type(
                element,
                variable_types,
                function_return_types,
                class_field_types,
            )
            for element in node.elts
        ]

        # 所有元素类型一致时，保留具体类型
        if all(
            item_type is not None
            and item_type == item_types[0]
            for item_type in item_types
        ):
            return item_types[0]

        # 存在不同类型或部分元素无法确定时，使用 Any
        if any(item_type is not None for item_type in item_types):
            return "Any"

        return None



@_guard_type_inference_recursion
def _infer_dict_value_type(
    node: ast.AST | None,
    variable_types: dict[str, str] | None = None,
    function_return_types: dict[str, str] | None = None,
    class_field_types: dict[str, dict[str, str]] | None = None,
    depth: int = 1,
) -> str | None:
    """推断字典或 defaultdict 中指定层级的 Value 类型。"""

    variable_types = variable_types or {}
    function_return_types = function_return_types or {}
    class_field_types = class_field_types or {}

    if node is None or depth < 1:
        return None


    # 处理已经记录类型的变量及属性
    if isinstance(node, (ast.Name, ast.Attribute)):
        container_name = get_call_name(node)

        if container_name:
            return variable_types.get(
                f"{container_name}" + "{}" * depth
            )

    # 处理字典下标访问
    if isinstance(node, ast.Subscript):
        root_name = get_root_name(node)
        subscript_depth = 0
        current = node

        while isinstance(current, ast.Subscript):
            subscript_depth += 1
            current = current.value

        if root_name:
            return variable_types.get(
                f"{root_name}" + "{}" * (
                    subscript_depth + depth
                )
            )

        return None

    # 处理 defaultdict(factory)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "defaultdict"
    ):
        if not node.args:
            return None

        factory = node.args[0]

        # lambda: defaultdict(set) 等嵌套形式
        if isinstance(factory, ast.Lambda):
            if depth == 1:
                return _infer_expression_type(
                    factory.body,
                    variable_types,
                    function_return_types,
                    class_field_types,
                )

            return _infer_dict_value_type(
                factory.body,
                variable_types,
                function_return_types,
                class_field_types,
                depth - 1,
            )

        # defaultdict(set)、defaultdict(list) 等形式
        if isinstance(factory, ast.Name):
            if depth > 1:
                return None

            return (
                BUILTIN_CONSTRUCTOR_TYPES.get(factory.id)
                or function_return_types.get(factory.id)
                or (
                    factory.id
                    if factory.id[:1].isupper()
                    else None
                )
            )

        if depth == 1:
            return _infer_expression_type(
                factory,
                variable_types,
                function_return_types,
                class_field_types,
            )

        return _infer_dict_value_type(
            factory,
            variable_types,
            function_return_types,
            class_field_types,
            depth - 1,
        )

    # 处理函数调用返回的字典结构
    if isinstance(node, ast.Call):
        function_name = get_call_name(node.func)

        if function_name:
            return function_return_types.get(
                f"{function_name}" + "{}" * depth
            )

    # 处理普通字典字面量
    if isinstance(node, ast.Dict):
        if depth == 1:
            value_types = [
                _infer_expression_type(
                    value,
                    variable_types,
                    function_return_types,
                    class_field_types,
                )
                for value in node.values
            ]
        else:
            value_types = [
                _infer_dict_value_type(
                    value,
                    variable_types,
                    function_return_types,
                    class_field_types,
                    depth - 1,
                )
                for value in node.values
            ]

        if (
            value_types
            and all(
                item is not None and item == value_types[0]
                for item in value_types
            )
        ):
            return value_types[0]

    return None


@dataclass
class _FlowExitState:
    """记录一条控制流退出路径的状态。"""

    kind: str
    types: dict[str, str]
    annotated_names: set[str]
    exception_type: str | None = None

@_guard_type_inference_recursion
def _infer_dict_value_item_type(
    node: ast.AST | None,
    variable_types: dict[str, str] | None = None,
    function_return_types: dict[str, str] | None = None,
    depth: int = 1,
) -> str | None:
    """推断字典 Value 为容器时，其内部元素的类型。"""

    variable_types = variable_types or {}
    function_return_types = function_return_types or {}

    if node is None or depth < 1:
        return None

    # 处理函数调用返回的容器元素类型
    if isinstance(node, ast.Call):
        function_name = get_call_name(node.func)

        if function_name:
            return function_return_types.get(
                f"{function_name}" + "{}" * depth + "[]"
            )

    if isinstance(node, ast.Dict):
        if depth == 1:
            item_types = [
                _infer_iterable_item_type(
                    value,
                    variable_types,
                    function_return_types,
                )
                for value in node.values
            ]
        else:
            item_types = [
                _infer_dict_value_item_type(
                    value,
                    variable_types,
                    function_return_types,
                    depth - 1,
                )
                for value in node.values
            ]

        if (
            item_types
            and all(
                item is not None and item == item_types[0]
                for item in item_types
            )
        ):
            return item_types[0]

    if isinstance(node, (ast.Name, ast.Attribute)):
        container_name = get_call_name(node)

        if container_name:
            return variable_types.get(
                f"{container_name}" + "{}" * depth + "[]"
            )

    return None

def _exception_handler_match(
    exception_type: str | None,
    handler_type: ast.expr | None,
) -> bool | None:
    """
    判断异常是否可能被当前 except 分支捕获。

    True：确定可以捕获
    False：确定不能捕获
    None：暂时无法确定
    """

    # 不指定异常类型的 except 可以捕获所有异常
    if handler_type is None:
        return True

    if not exception_type:
        return None

    # 支持 except (TypeError, ValueError)
    if isinstance(handler_type, ast.Tuple):
        handler_nodes = handler_type.elts
    else:
        handler_nodes = [handler_type]

    handler_names = []

    for handler_node in handler_nodes:
        name = get_call_name(handler_node)

        if name:
            handler_names.append(name)

    if not handler_names:
        return None

    raised_name = exception_type.rsplit(".", 1)[-1]

    raised_is_builtin = (
        "." not in exception_type
        or exception_type.startswith("builtins.")
    )

    raised_class = (
        getattr(builtins, raised_name, None)
        if raised_is_builtin
        else None
    )

    # 自定义异常暂时优先进行名称匹配
    if raised_name in {
        name.rsplit(".", 1)[-1]
        for name in handler_names
    }:
        return True

    # 所有正常执行到 raise 的异常都属于 BaseException
    if "BaseException" in handler_names:
        return True

    if not (
        isinstance(raised_class, type)
        and issubclass(raised_class, BaseException)
    ):
        return None

    has_unknown_handler = False

    for handler_name in handler_names:

        handler_short_name = handler_name.rsplit(
            ".",
            1,
        )[-1]

        handler_is_builtin = (
            "." not in handler_name
            or handler_name.startswith("builtins.")
        )

        handler_class = (
            getattr(builtins, handler_short_name, None)
            if handler_is_builtin
            else None
        )

        if not (
            isinstance(handler_class, type)
            and issubclass(handler_class, BaseException)
        ):
            has_unknown_handler = True
            continue

        if issubclass(raised_class, handler_class):
            return True

    if has_unknown_handler:
        return None

    return False


class _VariableTypeCollector(ast.NodeVisitor):
    """收集当前作用域中可以静态推断的变量及实例属性类型。"""



    def __init__(
        self,
        initial_types: dict[str, str] | None = None,
        function_return_types: dict[str, str] | None = None,
        function_return_item_types: dict[str, str] | None = None,
        class_field_types: dict[str, dict[str, str]] | None = None,
        class_field_item_types: dict[tuple[str, str], str] | None = None,
        import_info: dict | None = None,
    ):
        self.types: dict[str, str] = dict(
            initial_types or {}
        )

        # 保存当前作用域的导入信息，用于解析异常类型
        self.import_info = import_info or _empty_import_info()

        # 保存每个函数调用的接收对象类型
        self.call_receiver_types: dict[int, str | None] = {}

        # 保存每层循环中 break 发生时的变量类型状态
        self.loop_break_states: list[
            list[tuple[dict[str, str], set[str]]]
        ] = []

        # 保存每层循环中 continue 发生时的变量类型状态
        self.loop_continue_states: list[
            list[tuple[dict[str, str], set[str]]]
        ] = []

        # 保存每层 try 语句中的控制流退出状态
        self.flow_exit_state_stack: list[
            list[_FlowExitState]
        ] = []

        # 记录每层 try 进入时的循环嵌套深度
        self.try_loop_depth_stack: list[int] = []

        # 保存每个函数调用发生时的变量类型
        self.call_variable_types: dict[
            int, dict[str, str]
        ] = {}

        self.annotated_names: set[str] = set()

        self.function_return_types: dict[str, str] = dict(
            function_return_types or {}
        )

        self.function_return_item_types: dict[str, str] = dict(
            function_return_item_types or {}
        )

        self.class_field_types: dict[str, dict[str, str]] = dict(
            class_field_types or {}
        )

        self.class_field_item_types: dict[
            tuple[str, str], str
        ] = dict(class_field_item_types or {})

    def visit_Call(self, node: ast.Call):
        """记录函数调用类型，并推断列表 append/extend 的元素类型。"""

        if isinstance(node.func, ast.Attribute):
            receiver_type = _infer_expression_type(
                node.func.value,
                self.types,
                self.function_return_types,
                self.class_field_types,
            )

            self.call_receiver_types[id(node)] = receiver_type

        # 保留原来的调用点类型快照
        self.call_variable_types[id(node)] = dict(
            self.types
        )

        # 先遍历调用对象和参数
        self.generic_visit(node)

        # 只处理属性方法调用
        if not isinstance(node.func, ast.Attribute):
            return

        method_name = node.func.attr

        # 只处理列表的 append 和 extend
        if method_name not in {"append", "extend"}:
            return

        if not node.args:
            return

        # 确认接收对象是列表
        receiver_type = _infer_expression_type(
            node.func.value,
            self.types,
            self.function_return_types,
            self.class_field_types,
        )

        if receiver_type != "list":
            return

        # 获取列表变量名称
        receiver_name = self._target_name(
            node.func.value
        )

        if not receiver_name:
            return

        # append：直接推断添加元素的类型
        if method_name == "append":
            item_type = _infer_expression_type(
                node.args[0],
                self.types,
                self.function_return_types,
                self.class_field_types,
            )

        # extend：推断被扩展列表中的元素类型
        else:
            item_type = _infer_iterable_item_type(
                node.args[0],
                self.types,
                self.function_return_types,
                self.function_return_item_types,
                self.class_field_types,
                self.class_field_item_types,
            )

        # 记录列表元素类型
        if item_type:
            item_key = f"{receiver_name}[]"

            existing_type = self.types.get(item_key)

            if existing_type is None:
                self.types[item_key] = item_type

            elif existing_type != item_type:
                # 出现不同元素类型时，将元素类型扩大为 Any。
                # 后续追加元素时继续保留 Any，避免错误恢复为单一类型。
                self.types[item_key] = "Any"

    @staticmethod
    def _target_name(target: ast.AST) -> str | None:
        if isinstance(target, ast.Name):
            return target.id

        if isinstance(target, ast.Attribute):
            return get_call_name(target)

        return None

    def _record(
        self,
        target: ast.AST,
        type_name: str | None,
    ):
        target_name = self._target_name(target)

        if target_name and type_name:
            self.types[target_name] = type_name

    def visit_AnnAssign(self, node: ast.AnnAssign):
        target_name = self._target_name(node.target)

        if target_name:
            type_name = _annotation_type_name(node.annotation)

            if type_name:
                self._record(node.target, type_name)
                self.annotated_names.add(target_name)

            item_type = _annotation_element_type_name(
                node.annotation
            )

            if item_type:
                self.types[f"{target_name}[]"] = item_type

            dict_value_type = _annotation_dict_value_type_name(
                node.annotation
            )

            if dict_value_type:
                self.types[f"{target_name}{{}}"] = dict_value_type

        if node.value is not None:
            self.visit(node.value)


    def visit_Assign(self, node: ast.Assign):
        # 1. 推断新赋值表达式的类型
        type_name = _infer_expression_type(
            node.value,
            self.types,
            self.function_return_types,
            self.class_field_types,
        )

        # 2. 推断容器元素类型
        item_type = _infer_iterable_item_type(
            node.value,
            self.types,
            self.function_return_types,
            self.function_return_item_types,
            self.class_field_types,
            self.class_field_item_types,
        )

        # 3. 推断字典 Value 类型及其容器元素类型
        dict_value_types = []
        dict_value_item_types = []

        depth = 1

        while True:
            value_type = _infer_dict_value_type(
                node.value,
                self.types,
                self.function_return_types,
                self.class_field_types,
                depth,
            )

            if value_type is None:
                break

            dict_value_types.append(value_type)

            # 如果当前 Value 是列表、元组等容器，
            # 进一步推断其内部元素类型
            dict_value_item_type = _infer_dict_value_item_type(
                node.value,
                self.types,
                self.function_return_types,
                depth,
            )

            dict_value_item_types.append(dict_value_item_type)

            depth += 1

        # 先分析右侧表达式，保留赋值前的变量类型
        self.visit(node.value)

        # 4. 处理赋值目标
        for target in node.targets:
            target_name = self._target_name(target)

            if not target_name:
                continue

            # 显式类型注解优先保留
            if target_name in self.annotated_names:
                continue

            # 5. 清理旧的变量类型
            self.types.pop(target_name, None)

            # 清理旧的容器元素类型
            self.types.pop(
                f"{target_name}[]",
                None,
            )

            # 清理旧的字典 Value 类型，包括嵌套字典
            dict_prefix = f"{target_name}" + "{}"

            for key in list(self.types):
                if key.startswith(dict_prefix):
                    self.types.pop(key, None)

            # 6. 如果新表达式无法推断类型，
            # 保持未知状态，不继承旧类型
            if type_name is None:
                continue

            # 7. 记录新的变量类型
            self._record(target, type_name)

            # 8. 记录新的容器元素类型
            if item_type:
                self.types[f"{target_name}[]"] = item_type

            # 9. 记录新的字典 Value 类型及其容器元素类型
            for depth, value_type in enumerate(
                    dict_value_types,
                    start=1,
            ):
                dict_key = f"{target_name}" + "{}" * depth

                self.types[dict_key] = value_type

                dict_value_item_type = dict_value_item_types[depth - 1]

                if dict_value_item_type:
                    self.types[f"{dict_key}[]"] = dict_value_item_type

    def visit_NamedExpr(self, node: ast.NamedExpr):
        """处理海象运算符，并及时更新变量类型。"""

        # 1. 推断右侧表达式的类型
        type_name = _infer_expression_type(
            node.value,
            self.types,
            self.function_return_types,
            self.class_field_types,
        )

        # 2. 推断容器元素类型
        item_type = _infer_iterable_item_type(
            node.value,
            self.types,
            self.function_return_types,
            self.function_return_item_types,
            self.class_field_types,
            self.class_field_item_types,
        )

        # 3. 推断字典 Value 类型
        dict_value_types = []
        depth = 1

        while True:
            value_type = _infer_dict_value_type(
                node.value,
                self.types,
                self.function_return_types,
                self.class_field_types,
                depth,
            )

            if value_type is None:
                break

            dict_value_types.append(value_type)
            depth += 1

        # 4. 先分析右侧表达式
        # 保留赋值发生前的变量类型，正确处理嵌套调用
        self.visit(node.value)

        # 5. 获取赋值目标
        target_name = self._target_name(node.target)

        if not target_name:
            return

        # 显式类型注解优先保留
        if target_name in self.annotated_names:
            return

        # 6. 清理旧的变量类型
        self.types.pop(target_name, None)

        # 清理旧的容器元素类型
        self.types.pop(
            f"{target_name}[]",
            None,
        )

        # 清理旧的字典 Value 类型
        dict_prefix = f"{target_name}" + "{}"

        for key in list(self.types):
            if key.startswith(dict_prefix):
                self.types.pop(key, None)

        # 7. 新表达式无法推断时，保持未知状态
        if type_name is None:
            return

        # 8. 记录新的变量类型
        self._record(node.target, type_name)

        # 9. 记录新的容器元素类型
        if item_type:
            self.types[f"{target_name}[]"] = item_type

        # 10. 记录新的字典 Value 类型
        for depth, value_type in enumerate(
                dict_value_types,
                start=1,
        ):
            self.types[
                f"{target_name}" + "{}" * depth
                ] = value_type

    def _merge_loop_exit_states(
            self,
            break_states: list[
                tuple[dict[str, str], set[str]]
            ],
            include_normal_exit: bool = True,
    ):
        """合并正常结束和 break 退出时的变量类型。"""

        type_states = []
        annotation_states = []

        # 加入正常结束循环后的状态
        if include_normal_exit:
            type_states.append(self.types.copy())
            annotation_states.append(
                self.annotated_names.copy()
            )

        # 加入 break 发生时的状态
        for types, names in break_states:
            type_states.append(types)
            annotation_states.append(names)

        if not type_states:
            return

        # 只保留所有退出路径中类型一致的变量
        merged_types = type_states[0].copy()

        for state in type_states[1:]:
            merged_types = {
                name: type_name
                for name, type_name in merged_types.items()
                if state.get(name) == type_name
            }

        self.types = merged_types

        # 合并显式类型注解
        merged_annotations = annotation_states[0].copy()

        for names in annotation_states[1:]:
            merged_annotations.intersection_update(names)

        self.annotated_names = merged_annotations

    def _record_flow_exit(
            self,
            kind: str,
            exception_type: str | None = None,
    ) -> bool:
        """记录当前 try 作用域中的控制流退出状态。"""

        if not self.flow_exit_state_stack:
            return False

        # break 和 continue 需要判断当前 try 与循环的嵌套关系。
        if kind in {"break", "continue"}:
            if not self.try_loop_depth_stack:
                return False

            current_loop_depth = len(
                self.loop_break_states
            )

            current_try_loop_depth = (
                self.try_loop_depth_stack[-1]
            )

            # 如果当前循环比 try 进入时更深，
            # 说明这个循环位于 try 内部。
            # break / continue 应当先由当前循环处理。
            if current_loop_depth != current_try_loop_depth:
                return False

        self.flow_exit_state_stack[-1].append(
            _FlowExitState(
                kind=kind,
                types=self.types.copy(),
                annotated_names=self.annotated_names.copy(),
                exception_type=exception_type,
            )
        )

        return True

    def visit_Break(self, node: ast.Break):
        """记录 break 发生时的变量类型状态。"""

        # 如果处于 try 中，先记录退出状态。
        # 等 finally 执行完毕后，再更新循环状态。
        if self._record_flow_exit("break"):
            return True

        if self.loop_break_states:
            self.loop_break_states[-1].append(
                (
                    self.types.copy(),
                    self.annotated_names.copy(),
                )
            )

        return True

    def visit_Continue(self, node: ast.Continue):
        """记录 continue 发生时的变量类型状态。"""

        if self._record_flow_exit("continue"):
            return True

        if self.loop_continue_states:
            self.loop_continue_states[-1].append(
                (
                    self.types.copy(),
                    self.annotated_names.copy(),
                )
            )

        return True

    def visit_Return(self, node: ast.Return):
        """处理 return，终止当前执行路径。"""

        # 先分析 return 表达式
        self.generic_visit(node)

        self._record_flow_exit("return")

        return True

    def visit_Raise(self, node: ast.Raise):
        """处理 raise，终止当前执行路径。"""

        # 先分析异常表达式
        self.generic_visit(node)

        exception_type = None

        if node.exc is not None:
            if isinstance(node.exc, ast.Call):
                exception_type = get_call_name(
                    node.exc.func
                )
            else:
                exception_name = get_call_name(
                    node.exc
                )

                if exception_name:
                    exception_type = self.types.get(
                        exception_name,
                        exception_name,
                    )

        self._record_flow_exit(
            "raise",
            exception_type=exception_type,
        )

        return True

    def _record_unreachable_calls(self, node: ast.AST):
        """记录不可达代码中的调用点，但不修改变量类型。"""

        nested_scopes = (
            ast.FunctionDef,
            ast.AsyncFunctionDef,
            ast.ClassDef,
            ast.Lambda,
        )

        if isinstance(node, nested_scopes):
            return

        stack = [node]

        while stack:
            current = stack.pop()

            # 不进入嵌套作用域
            if current is not node and isinstance(
                current,
                nested_scopes,
            ):
                continue

            if isinstance(current, ast.Call):

                if isinstance(current.func, ast.Attribute):
                    receiver_type = _infer_expression_type(
                        current.func.value,
                        self.types,
                        self.function_return_types,
                        self.class_field_types,
                    )

                    self.call_receiver_types[id(current)] = (
                        receiver_type
                    )

                self.call_variable_types[id(current)] = dict(
                    self.types
                )

            stack.extend(ast.iter_child_nodes(current))

    def _visit_statements(
            self,
            statements: list[ast.stmt],
    ) -> bool:
        """按执行顺序遍历语句，并记录不可达代码中的调用点。"""

        for index, statement in enumerate(statements):
            terminated = self.visit(statement)

            if terminated:

                # 后续语句不可执行，只记录其中的函数调用
                for unreachable_statement in statements[index + 1:]:
                    self._record_unreachable_calls(
                        unreachable_statement
                    )

                return True

        return False

    def _visit_block_with_exits(
            self,
            statements: list[ast.stmt],
    ) -> list[_FlowExitState]:
        """分析一个语句块，收集正常结束和非正常退出路径。"""

        exits = []

        self.flow_exit_state_stack.append(exits)
        self.try_loop_depth_stack.append(
            len(self.loop_break_states)
        )

        try:
            terminated = self._visit_statements(statements)
        finally:
            self.flow_exit_state_stack.pop()
            self.try_loop_depth_stack.pop()

        outcomes = list(exits)

        # 如果存在正常执行路径，记录当前变量状态。
        if not terminated:
            outcomes.insert(
                0,
                _FlowExitState(
                    kind="normal",
                    types=self.types.copy(),
                    annotated_names=self.annotated_names.copy(),
                ),
            )

        return outcomes

    def visit_For(self, node: ast.For):
        """分析循环体，并考虑循环可能执行零次的情况。"""

        # 1. 分析迭代对象
        self.visit(node.iter)

        item_type = _infer_iterable_item_type(
            node.iter,
            self.types,
            self.function_return_types,
            self.function_return_item_types,
            self.class_field_types,
            self.class_field_item_types,
        )

        # 2. 保存进入循环前的状态
        original_types = self.types.copy()
        original_annotated_names = self.annotated_names.copy()

        self.types = original_types.copy()
        self.annotated_names = original_annotated_names.copy()

        # 3. 推断循环变量类型
        if isinstance(node.target, ast.Name):
            target_name = node.target.id

            if target_name not in self.annotated_names:
                self.types.pop(target_name, None)
                self.types.pop(f"{target_name}[]", None)

                dict_prefix = f"{target_name}{{}}"

                for key in list(self.types):
                    if key.startswith(dict_prefix):
                        self.types.pop(key, None)

                if item_type:
                    self._record(node.target, item_type)

        # 4. 分析循环体，记录 break 状态
        break_states = []
        continue_states = []

        self.loop_break_states.append(break_states)
        self.loop_continue_states.append(continue_states)

        try:
            body_terminated = self._visit_statements(node.body)
        finally:
            self.loop_break_states.pop()
            self.loop_continue_states.pop()

        # 5. 收集循环体中所有可能的执行结果
        body_states = []

        # 如果循环体存在正常执行结束的路径，保存该路径
        if not body_terminated:
            body_states.append(
                (
                    self.types.copy(),
                    self.annotated_names.copy(),
                )
            )

        # 加入 continue 发生时的状态
        body_states.extend(continue_states)

        # 6. 以循环前状态作为可能的零次执行路径
        self.types = original_types.copy()
        self.annotated_names = original_annotated_names.copy()

        # 7. 合并所有可能正常结束的路径
        for state_types, state_annotations in body_states:
            self.types = {
                key: value
                for key, value in self.types.items()
                if state_types.get(key) == value
            }

            self.annotated_names.intersection_update(
                state_annotations
            )

        # 8. 正常结束循环时执行 else
        else_terminated = self._visit_statements(
            node.orelse
        )

        # 8.1 收集循环中可能新增的列表元素类型
        container_type_states = [original_types]

        container_type_states.extend(
            state_types
            for state_types, _ in body_states
        )

        container_type_states.extend(
            state_types
            for state_types, _ in break_states
        )

        # 加入执行 else 后的类型状态
        container_type_states.append(
            self.types.copy()
        )

        loop_item_types = {}

        # 当前先处理直接列表的元素类型
        container_item_keys = {
            key
            for state in container_type_states
            for key in state
            if (
                key.endswith("[]")
                and key.count("[]") == 1
                and "{}" not in key
            )
        }

        for key in container_item_keys:

            candidates = {
                state[key]
                for state in container_type_states
                if key in state
            }

            # 只有所有已知元素类型一致时才保留
            if len(candidates) == 1:
                loop_item_types[key] = next(
                    iter(candidates)
                )

        # 9. 合并正常结束和 break 退出两种情况
        self._merge_loop_exit_states(
            break_states,
            include_normal_exit=not else_terminated,
        )

        # 9.1 恢复循环中新增的列表元素类型
        for key, item_type in loop_item_types.items():

            variable_name = key[:-2]

            # 只有变量最终仍然是列表时才保留元素类型
            if self.types.get(variable_name) == "list":
                self.types[key] = item_type

        # 10. 如果 else 已终止，且不存在 break 路径，
        # 则整个循环语句终止
        return else_terminated and not break_states

    def visit_While(self, node: ast.While):
        """分析 while 循环，并考虑循环可能执行零次的情况。"""

        # 1. 分析循环条件
        self.visit(node.test)

        # 2. 保存进入循环前的状态
        original_types = self.types.copy()
        original_annotated_names = self.annotated_names.copy()

        self.types = original_types.copy()
        self.annotated_names = original_annotated_names.copy()

        # 3. 分析循环体，记录 break 状态
        break_states = []
        continue_states = []

        self.loop_break_states.append(break_states)
        self.loop_continue_states.append(continue_states)

        try:
            body_terminated = self._visit_statements(node.body)
        finally:
            self.loop_break_states.pop()
            self.loop_continue_states.pop()

        # 5. 收集循环体中所有可能的执行结果
        body_states = []

        # 如果循环体存在正常执行结束的路径，保存该路径
        if not body_terminated:
            body_states.append(
                (
                    self.types.copy(),
                    self.annotated_names.copy(),
                )
            )

        # 加入 continue 发生时的状态
        body_states.extend(continue_states)

        # 6. 以循环前状态作为可能的零次执行路径
        self.types = original_types.copy()
        self.annotated_names = original_annotated_names.copy()

        # 7. 合并所有可能正常结束的路径
        for state_types, state_annotations in body_states:
            self.types = {
                key: value
                for key, value in self.types.items()
                if state_types.get(key) == value
            }

            self.annotated_names.intersection_update(
                state_annotations
            )

        # 8. 正常结束循环时执行 else
        else_terminated = self._visit_statements(
            node.orelse
        )

        # 9. 合并正常结束和 break 退出两种情况
        self._merge_loop_exit_states(
            break_states,
            include_normal_exit=not else_terminated,
        )

        # 10. 判断整个循环是否终止
        return else_terminated and not break_states

    def visit_If(self, node: ast.If):
        """分别分析 if/else 分支，并识别已经终止的执行路径。"""

        # 1. 分析条件表达式
        self.visit(node.test)

        # 2. 保存进入分支前的状态
        original_types = self.types.copy()
        original_annotated_names = self.annotated_names.copy()

        # 3. 分析 if 分支
        self.types = original_types.copy()
        self.annotated_names = original_annotated_names.copy()

        body_terminated = self._visit_statements(node.body)

        body_types = self.types.copy()
        body_annotated_names = self.annotated_names.copy()

        # 4. 恢复初始状态，分析 else 分支
        self.types = original_types.copy()
        self.annotated_names = original_annotated_names.copy()

        else_terminated = self._visit_statements(node.orelse)

        else_types = self.types.copy()
        else_annotated_names = self.annotated_names.copy()

        # 5. 根据两条路径的执行状态合并变量类型
        if body_terminated and else_terminated:
            # 两条路径都已经终止，没有后续可执行路径
            self.types = {}
            self.annotated_names = set()

        elif body_terminated:
            # if 分支终止，只保留 else 分支
            self.types = else_types
            self.annotated_names = else_annotated_names

        elif else_terminated:
            # else 分支终止，只保留 if 分支
            self.types = body_types
            self.annotated_names = body_annotated_names

        else:
            # 两条路径均可继续，只保留类型一致的变量
            self.types = {
                key: value
                for key, value in body_types.items()
                if else_types.get(key) == value
            }

            self.annotated_names = (
                    body_annotated_names & else_annotated_names
            )

        # 6. 只有两条路径都终止时，整个 if 才终止
        return body_terminated and else_terminated

    def _exception_matches_handler(
        self,
        exception_type: str | None,
        handler_type: ast.expr | None,
    ) -> bool:
        """判断显式抛出的异常是否匹配 except 分支。"""

        # 不指定异常类型的 except 可以捕获所有异常
        if handler_type is None:
            return True

        if not exception_type:
            return False

        # 处理 except (ValueError, TypeError)
        if isinstance(handler_type, ast.Tuple):
            return any(
                self._exception_matches_handler(
                    exception_type,
                    item,
                )
                for item in handler_type.elts
            )

        handler_name = get_call_name(handler_type)

        if not handler_name:
            return False

        raised_name = exception_type.rsplit(".", 1)[-1]
        caught_name = handler_name.rsplit(".", 1)[-1]

        # 优先匹配异常类名称
        if raised_name == caught_name:
            return True

        # 处理 Python 内置异常的继承关系
        raised_class = getattr(
            builtins,
            raised_name,
            None,
        )

        handler_class = getattr(
            builtins,
            caught_name,
            None,
        )

        if (
            isinstance(raised_class, type)
            and isinstance(handler_class, type)
        ):
            return issubclass(
                raised_class,
                handler_class,
            )

        return False

    def visit_Try(self, node: ast.Try):
        """第一阶段：处理不含 except 和 else 的 try/finally。"""

        def merge_states(
                states: list[_FlowExitState],
        ) -> tuple[dict[str, str], set[str]]:
            """合并多条控制流路径中的变量类型。"""

            merged_types = states[0].types.copy()

            merged_annotations = (
                states[0].annotated_names.copy()
            )

            for state in states[1:]:
                merged_types = {
                    key: value
                    for key, value in merged_types.items()
                    if state.types.get(key) == value
                }

                merged_annotations.intersection_update(
                    state.annotated_names
                )

            return merged_types, merged_annotations

        # 第一阶段：处理只有 except 的 try/except
        if (
            node.handlers
            and not node.orelse
            and not node.finalbody
        ):
            # 1. 保存进入 try 之前的状态
            original_state = _FlowExitState(
                kind="normal",
                types=self.types.copy(),
                annotated_names=self.annotated_names.copy(),
            )

            # 2. 分析 try 主体
            body_outcomes = self._visit_block_with_exits(
                node.body
            )

            outcomes = []

            # 判断 try 主体是否存在显式 raise
            has_explicit_raise = any(
                state.kind == "raise"
                for state in body_outcomes
            )

            if has_explicit_raise:

                # 3. 根据实际异常类型匹配 except 分支
                for state in body_outcomes:

                    # 非异常退出路径直接保留
                    if state.kind != "raise":
                        outcomes.append(state)
                        continue

                    definitely_caught = False

                    for handler in node.handlers:

                        match_result = _exception_handler_match(
                            state.exception_type,
                            handler.type,
                        )

                        if match_result is False:
                            continue

                        # 从发生异常时的变量状态开始分析
                        self.types = state.types.copy()
                        self.annotated_names = (
                            state.annotated_names.copy()
                        )

                        handler_outcomes = (
                            self._visit_block_with_exits(
                                handler.body
                            )
                        )

                        outcomes.extend(handler_outcomes)

                        if match_result is True:
                            definitely_caught = True
                            break

                    # 没有确定被捕获的异常，保留原异常退出路径
                    if not definitely_caught:
                        outcomes.append(state)

            else:

                # 暂时保留原有的保守策略：
                # try 主体没有显式 raise 时，仍考虑潜在异常
                # 避免影响已有的隐式异常分支分析。

                outcomes.extend(body_outcomes)

                for handler in node.handlers:
                    self.types = original_state.types.copy()
                    self.annotated_names = (
                        original_state.annotated_names.copy()
                    )

                    handler_outcomes = (
                        self._visit_block_with_exits(
                            handler.body
                        )
                    )

                    outcomes.extend(handler_outcomes)

            # 7. 将非正常退出传递给外层 try 或循环
            for state in outcomes:

                if state.kind == "normal":
                    continue

                self.types = state.types.copy()
                self.annotated_names = (
                    state.annotated_names.copy()
                )

                recorded = self._record_flow_exit(
                    state.kind,
                    exception_type=state.exception_type,
                )

                if recorded:
                    continue

                if (
                    state.kind == "break"
                    and self.loop_break_states
                ):
                    self.loop_break_states[-1].append(
                        (
                            state.types.copy(),
                            state.annotated_names.copy(),
                        )
                    )

                elif (
                    state.kind == "continue"
                    and self.loop_continue_states
                ):
                    self.loop_continue_states[-1].append(
                        (
                            state.types.copy(),
                            state.annotated_names.copy(),
                        )
                    )

            # 8. 合并所有正常结束的路径
            normal_outcomes = [
                state
                for state in outcomes
                if state.kind == "normal"
            ]

            if normal_outcomes:
                merged_types, merged_annotations = (
                    merge_states(normal_outcomes)
                )

                self.types = merged_types
                self.annotated_names = merged_annotations

                return False

            # 9. 没有正常结束路径，保留退出状态
            if outcomes:
                merged_types, merged_annotations = (
                    merge_states(outcomes)
                )

                self.types = merged_types
                self.annotated_names = merged_annotations

            else:
                self.types = original_state.types.copy()
                self.annotated_names = (
                    original_state.annotated_names.copy()
                )

            return True

        # 暂时保留其他 try 结构的原有处理方式
        if node.handlers or node.orelse:
            self.generic_visit(node)
            return False



        # 1. 分析 try 主体
        body_exits = []

        self.flow_exit_state_stack.append(body_exits)
        self.try_loop_depth_stack.append(
            len(self.loop_break_states)
        )

        try:
            body_terminated = self._visit_statements(
                node.body
            )
        finally:
            self.flow_exit_state_stack.pop()
            self.try_loop_depth_stack.pop()

        # 2. 收集 try 主体的所有退出路径
        incoming_states = list(body_exits)

        if not body_terminated:
            incoming_states.insert(
                0,
                _FlowExitState(
                    kind="normal",
                    types=self.types.copy(),
                    annotated_names=self.annotated_names.copy(),
                ),
            )

        if not incoming_states:
            self.types = {}
            self.annotated_names = set()
            return True

        # 3. 对每一条退出路径分别执行 finally
        final_outcomes = []

        for incoming_state in incoming_states:

            # 恢复当前退出路径的变量状态
            self.types = incoming_state.types.copy()
            self.annotated_names = (
                incoming_state.annotated_names.copy()
            )

            final_exits = []

            self.flow_exit_state_stack.append(final_exits)
            self.try_loop_depth_stack.append(
                len(self.loop_break_states)
            )

            try:
                final_terminated = self._visit_statements(
                    node.finalbody
                )
            finally:
                self.flow_exit_state_stack.pop()
                self.try_loop_depth_stack.pop()

            # finally 正常结束，保留原来的退出类型
            if not final_terminated:
                final_outcomes.append(
                    _FlowExitState(
                        kind=incoming_state.kind,
                        types=self.types.copy(),
                        annotated_names=self.annotated_names.copy(),
                        exception_type=incoming_state.exception_type,
                    )
                )

            # finally 中出现新的退出行为，
            # 新的退出行为覆盖原来的退出行为
            final_outcomes.extend(final_exits)

        if not final_outcomes:
            self.types = {}
            self.annotated_names = set()
            return True

        # 4. 将非正常退出状态传递给外层 try 或循环
        for state in final_outcomes:

            if state.kind == "normal":
                continue

            self.types = state.types.copy()
            self.annotated_names = (
                state.annotated_names.copy()
            )

            recorded = self._record_flow_exit(
                state.kind,
                exception_type=state.exception_type,
            )

            if recorded:
                continue

            if state.kind == "break" and self.loop_break_states:
                self.loop_break_states[-1].append(
                    (
                        state.types.copy(),
                        state.annotated_names.copy(),
                    )
                )

            elif (
                    state.kind == "continue"
                    and self.loop_continue_states
            ):
                self.loop_continue_states[-1].append(
                    (
                        state.types.copy(),
                        state.annotated_names.copy(),
                    )
                )

        # 5. 只合并能够正常继续执行的路径
        normal_outcomes = [
            state
            for state in final_outcomes
            if state.kind == "normal"
        ]

        if not normal_outcomes:
            # 没有正常执行路径，但仍然需要保留退出时的类型信息。
            # 后续不可达代码中的调用点需要使用这些类型快照。

            merged_types = final_outcomes[0].types.copy()

            merged_annotations = (
                final_outcomes[0].annotated_names.copy()
            )

            for state in final_outcomes[1:]:
                merged_types = {
                    key: value
                    for key, value in merged_types.items()
                    if state.types.get(key) == value
                }

                merged_annotations.intersection_update(
                    state.annotated_names
                )

            self.types = merged_types
            self.annotated_names = merged_annotations

            return True

        merged_types = normal_outcomes[0].types.copy()
        merged_annotations = (
            normal_outcomes[0].annotated_names.copy()
        )

        for state in normal_outcomes[1:]:
            merged_types = {
                key: value
                for key, value in merged_types.items()
                if state.types.get(key) == value
            }

            merged_annotations.intersection_update(
                state.annotated_names
            )

        self.types = merged_types
        self.annotated_names = merged_annotations

        return False

    def _visit_comprehension(
        self,
        node,
        result_nodes,
    ):
        """处理推导式中的生成器变量类型。"""

        original_types = self.types.copy()

        try:
            for generator in node.generators:

                self.visit(generator.iter)

                item_type = _infer_iterable_item_type(
                    generator.iter,
                    self.types,
                    self.function_return_types,
                    self.function_return_item_types,
                    self.class_field_types,
                    self.class_field_item_types,
                )

                if isinstance(generator.target, ast.Name):
                    target_name = generator.target.id

                    self.types.pop(target_name, None)
                    self.types.pop(
                        f"{target_name}[]",
                        None,
                    )

                    if item_type:
                        self._record(
                            generator.target,
                            item_type,
                        )

                for condition in generator.ifs:
                    self.visit(condition)

            for result_node in result_nodes:
                self.visit(result_node)

        finally:
            # 推导式变量不应泄漏到外部作用域
            self.types = original_types

    def visit_ListComp(self, node: ast.ListComp):
        self._visit_comprehension(
            node,
            [node.elt],
        )

    def visit_SetComp(self, node: ast.SetComp):
        self._visit_comprehension(
            node,
            [node.elt],
        )

    def visit_GeneratorExp(self, node: ast.GeneratorExp):
        self._visit_comprehension(
            node,
            [node.elt],
        )

    def visit_DictComp(self, node: ast.DictComp):
        self._visit_comprehension(
            node,
            [node.key, node.value],
        )

    def visit_AsyncFor(self, node: ast.AsyncFor):
        """异步循环使用相同的类型分析逻辑。"""
        return self.visit_For(node)

    # 不进入嵌套作用域
    def visit_FunctionDef(self, node):
        pass

    def visit_AsyncFunctionDef(self, node):
        pass

    def visit_ClassDef(self, node):
        pass


def _collect_variable_types(
    nodes: list[ast.stmt],
    arguments: ast.arguments | None = None,
    inherited_types: dict[str, str] | None = None,
    function_return_types: dict[str, str] | None = None,
    function_return_item_types: dict[str, str] | None = None,
    class_field_types: dict[str, dict[str, str]] | None = None,
    class_field_item_types: dict[tuple[str, str], str] | None = None,
    call_receiver_types: dict[int, str | None] | None = None,
    call_variable_types: dict[
        int, dict[str, str]
    ] | None = None,
    import_info: dict | None = None,

) -> dict[str, str]:
    """收集指定作用域中的变量类型。"""

    collector = _VariableTypeCollector(
        inherited_types,
        function_return_types,
        function_return_item_types,
        class_field_types,
        class_field_item_types,
        import_info=import_info,

    )

    if arguments is not None:
        all_arguments = (
            list(arguments.posonlyargs)
            + list(arguments.args)
            + list(arguments.kwonlyargs)
        )

        if arguments.vararg is not None:
            all_arguments.append(arguments.vararg)

        if arguments.kwarg is not None:
            all_arguments.append(arguments.kwarg)

        for argument in all_arguments:
            # 函数参数覆盖外部同名变量
            collector.types.pop(argument.arg, None)
            collector.types.pop(f"{argument.arg}[]", None)

            collector.types.pop(
                f"{argument.arg}{{}}",
                None,
            )

            type_name = _annotation_type_name(
                argument.annotation
            )

            if type_name:
                collector.types[argument.arg] = type_name
                collector.annotated_names.add(argument.arg)

            elif argument.arg in KNOWN_FIXTURE_TYPES:
                collector.types[argument.arg] = (
                    KNOWN_FIXTURE_TYPES[argument.arg]
                )

            item_type = _annotation_element_type_name(
                argument.annotation
            )

            if item_type:
                collector.types[f"{argument.arg}[]"] = item_type

            dict_value_type = _annotation_dict_value_type_name(
                argument.annotation
            )

            if dict_value_type:
                collector.types[
                    f"{argument.arg}{{}}"
                ] = dict_value_type

    collector._visit_statements(nodes)

    # 将调用接收对象的类型信息传递给外部
    if call_receiver_types is not None:
        call_receiver_types.update(
            collector.call_receiver_types
        )

    # 将每个调用点的变量类型快照传递给外部
    if call_variable_types is not None:
        call_variable_types.update(
            collector.call_variable_types
        )

    return collector.types



def _collect_function_return_types(
    tree: ast.Module,
    known_return_types: dict[str, str] | None = None,
    known_return_item_types: dict[str, str] | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """收集函数返回值注解，并尝试推断简单的未注解返回表达式。"""

    return_candidates = defaultdict(set)
    item_candidates = defaultdict(set)

    function_nodes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]

    for node in function_nodes:
        return_type = _annotation_type_name(node.returns)
        if return_type:
            return_candidates[node.name].add(return_type)

        item_type = _annotation_element_type_name(node.returns)
        if item_type:
            item_candidates[node.name].add(item_type)

    annotated_return_types = {
        name: next(iter(values))
        for name, values in return_candidates.items()
        if len(values) == 1
    }

    annotated_item_types = {
        name: next(iter(values))
        for name, values in item_candidates.items()
        if len(values) == 1
    }

    available_return_types = dict(known_return_types or {})
    available_return_types.update(annotated_return_types)

    available_item_types = dict(known_return_item_types or {})
    available_item_types.update(annotated_item_types)

    class ReturnCollector(ast.NodeVisitor):
        def __init__(self):
            self.values = []

        def visit_Return(self, node):
            if node.value is not None:
                self.values.append(node.value)

        def visit_FunctionDef(self, node):
            pass

        def visit_AsyncFunctionDef(self, node):
            pass

        def visit_ClassDef(self, node):
            pass

    for function_node in function_nodes:
        # 已有明确返回注解时，不覆盖注解结果。
        if _annotation_type_name(function_node.returns):
            continue

        local_types = _collect_variable_types(
            function_node.body,
            function_node.args,
            function_return_types=available_return_types,
            function_return_item_types=available_item_types,
        )

        return_collector = ReturnCollector()
        for statement in function_node.body:
            return_collector.visit(statement)

        inferred_types = set()
        inferred_item_types = set()

        # 保存每条返回路径的嵌套字典结构
        inferred_dict_structures = []

        for return_node in return_collector.values:
            inferred_type = _infer_expression_type(
                return_node,
                local_types,
                available_return_types,
            )

            if inferred_type:
                inferred_types.add(inferred_type)

            inferred_item_type = _infer_iterable_item_type(
                return_node,
                local_types,
                available_return_types,
                available_item_types,
            )

            if inferred_item_type:
                inferred_item_types.add(inferred_item_type)

            # 提取返回表达式中的嵌套字典结构
            structure = {}
            depth = 1

            while True:
                value_type = _infer_dict_value_type(
                    return_node,
                    local_types,
                    available_return_types,
                    depth=depth,
                )

                if value_type is None:
                    break

                structure["{}" * depth] = value_type

                item_type = _infer_dict_value_item_type(
                    return_node,
                    local_types,
                    available_return_types,
                    depth=depth,
                )

                if item_type:
                    structure["{}" * depth + "[]"] = item_type

                depth += 1

            inferred_dict_structures.append(structure)

        if len(inferred_types) == 1:
            return_candidates[function_node.name].add(
                next(iter(inferred_types))
            )

        if len(inferred_item_types) == 1:
            item_candidates[function_node.name].add(
                next(iter(inferred_item_types))
            )

        # 只保留所有返回路径中都一致的嵌套结构
        if inferred_dict_structures:
            common_keys = set(inferred_dict_structures[0])

            for structure in inferred_dict_structures[1:]:
                common_keys.intersection_update(structure)

            for structure_key in common_keys:
                structure_types = {
                    structure[structure_key]
                    for structure in inferred_dict_structures
                }

                if len(structure_types) == 1:
                    return_candidates[
                        f"{function_node.name}{structure_key}"
                    ].add(next(iter(structure_types)))

    return_types = {
        name: next(iter(values))
        for name, values in return_candidates.items()
        if len(values) == 1
    }

    return_item_types = {
        name: next(iter(values))
        for name, values in item_candidates.items()
        if len(values) == 1
    }

    return return_types, return_item_types


def _merge_unique_type_maps(
    maps: list[dict[str, str]],
) -> dict[str, str]:
    """只保留跨文件没有类型冲突的函数返回类型。"""

    candidates = defaultdict(set)

    for mapping in maps:
        for name, type_name in mapping.items():
            candidates[name].add(type_name)

    return {
        name: next(iter(values))
        for name, values in candidates.items()
        if len(values) == 1
    }


def _build_file_function_return_types(
    relative_path: str,
    import_info: dict,
    root: Path,
    return_types_by_file: dict[str, dict[str, str]],
    global_return_types: dict[str, str],
) -> dict[str, str]:
    """合并当前文件、本地导入函数及模块别名对应的返回类型。"""

    result = dict(global_return_types)
    result.update(return_types_by_file.get(relative_path, {}))

    # from package.module import function as alias
    for local_name, (base_module, original_name) in (
        import_info["symbol_aliases"].items()
    ):
        target_file = module_file(root, base_module)

        target_types = return_types_by_file.get(
            target_file or "",
            {},
        )

        # 同步映射函数本身及其嵌套字典结构
        # 先使用全局唯一类型，再使用目标模块的精确结果覆盖
        for source_types in (
                global_return_types,
                target_types,
        ):
            for source_name, return_type in source_types.items():

                if source_name == original_name:
                    suffix = ""

                elif source_name.startswith(original_name + "{}"):
                    suffix = source_name[len(original_name):]

                else:
                    continue

                result[f"{local_name}{suffix}"] = return_type

    # import package.module as alias
    module_targets = dict(import_info["module_aliases"])

    for imported_path in import_info["imported_module_paths"]:
        module_targets.setdefault(imported_path, imported_path)

    for local_module, target_module in module_targets.items():
        target_file = module_file(root, target_module)

        if target_file is None:
            continue

        target_types = return_types_by_file.get(
            target_file,
            {},
        )

        for function_name, return_type in target_types.items():
            result[f"{local_module}.{function_name}"] = return_type

    return result


def _build_file_function_return_item_types(
    relative_path: str,
    import_info: dict,
    root: Path,
    item_types_by_file: dict[str, dict[str, str]],
    global_item_types: dict[str, str],
) -> dict[str, str]:
    """合并当前文件及导入函数的容器元素返回类型。"""

    result = dict(global_item_types)
    result.update(item_types_by_file.get(relative_path, {}))

    for local_name, (base_module, original_name) in (
        import_info["symbol_aliases"].items()
    ):
        target_file = module_file(root, base_module)

        target_types = item_types_by_file.get(
            target_file or "",
            {},
        )

        item_type = target_types.get(
            original_name,
            global_item_types.get(original_name),
        )

        if item_type:
            result[local_name] = item_type

    module_targets = dict(import_info["module_aliases"])

    for imported_path in import_info["imported_module_paths"]:
        module_targets.setdefault(imported_path, imported_path)

    for local_module, target_module in module_targets.items():
        target_file = module_file(root, target_module)

        if target_file is None:
            continue

        target_types = item_types_by_file.get(target_file, {})

        for function_name, item_type in target_types.items():
            result[f"{local_module}.{function_name}"] = item_type

    return result



def _collect_class_field_types(
    tree: ast.Module,
) -> tuple[
    dict[str, dict[str, str]],
    dict[tuple[str, str], str],
]:
    """收集类字段的类型注解及容器元素类型。"""

    field_candidates = defaultdict(set)
    item_candidates = defaultdict(set)

    for class_node in (
        node for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
    ):
        class_name = class_node.name

        for statement in class_node.body:
            if isinstance(statement, ast.AnnAssign):
                if isinstance(statement.target, ast.Name):
                    field_name = statement.target.id
                    field_type = _annotation_type_name(
                        statement.annotation
                    )
                    item_type = _annotation_element_type_name(
                        statement.annotation
                    )

                    if field_type:
                        field_candidates[
                            (class_name, field_name)
                        ].add(field_type)

                    if item_type:
                        item_candidates[
                            (class_name, field_name)
                        ].add(item_type)

            if isinstance(
                statement,
                (ast.FunctionDef, ast.AsyncFunctionDef),
            ):
                for child in ast.walk(statement):
                    if not isinstance(child, ast.AnnAssign):
                        continue

                    if not isinstance(child.target, ast.Attribute):
                        continue

                    target_name = get_call_name(child.target)
                    if not target_name or not target_name.startswith("self."):
                        continue

                    field_name = target_name.split(".", 1)[1]
                    field_type = _annotation_type_name(
                        child.annotation
                    )
                    item_type = _annotation_element_type_name(
                        child.annotation
                    )

                    if field_type:
                        field_candidates[
                            (class_name, field_name)
                        ].add(field_type)

                    if item_type:
                        item_candidates[
                            (class_name, field_name)
                        ].add(item_type)

    fields_by_class = defaultdict(dict)

    for (class_name, field_name), values in field_candidates.items():
        if len(values) == 1:
            fields_by_class[class_name][field_name] = next(
                iter(values)
            )

    field_item_types = {
        key: next(iter(values))
        for key, values in item_candidates.items()
        if len(values) == 1
    }

    return dict(fields_by_class), field_item_types


def _merge_class_field_types(
    maps: list[dict[str, dict[str, str]]],
) -> dict[str, dict[str, str]]:
    """合并类字段类型，只保留没有冲突的字段。"""

    candidates = defaultdict(lambda: defaultdict(set))

    for mapping in maps:
        for class_name, fields in mapping.items():
            for field_name, type_name in fields.items():
                candidates[class_name][field_name].add(type_name)

    result = {}

    for class_name, fields in candidates.items():
        merged_fields = {
            field_name: next(iter(values))
            for field_name, values in fields.items()
            if len(values) == 1
        }

        if merged_fields:
            result[class_name] = merged_fields

    return result


def _merge_class_field_item_types(
    maps: list[dict[tuple[str, str], str]],
) -> dict[tuple[str, str], str]:
    """合并类字段的容器元素类型，只保留没有冲突的字段。"""

    candidates = defaultdict(set)

    for mapping in maps:
        for key, type_name in mapping.items():
            candidates[key].add(type_name)

    return {
        key: next(iter(values))
        for key, values in candidates.items()
        if len(values) == 1
    }


BUILTIN_METHODS = {
    "list": {
        "append", "extend", "insert", "remove",
        "pop", "clear", "index", "count",
        "sort", "reverse", "copy",
    },

    "dict": {
        "get", "keys", "values", "items",
        "update", "pop", "popitem",
        "setdefault", "clear", "copy",
    },

    "set": {
        "add", "clear", "copy", "difference",
        "discard", "intersection", "issubset",
        "issuperset", "pop", "remove",
        "union", "update",
    },

    "tuple": {
        "count", "index",
    },

    "str": {
        "capitalize", "casefold", "center",
        "count", "endswith", "find", "format",
        "index", "isalnum", "isalpha",
        "isdigit", "islower", "isupper", "isspace",
        "join", "lower", "lstrip", "replace",
        "rfind", "rsplit", "rstrip", "split",
        "splitlines", "startswith", "strip",
        "title", "upper", "partition",
        "rpartition", "removeprefix",
        "removesuffix", "encode",
        "expandtabs", "zfill",
    },

    "bytes": {
        "capitalize", "center", "count",
        "decode", "endswith", "find",
        "index", "join", "lower",
        "replace", "split", "splitlines",
        "startswith", "strip", "upper",
    },

    "bytearray": {
        "append", "extend", "insert",
        "pop", "remove", "clear",
        "copy", "decode", "reverse",
    },

    "int": {
        "bit_length", "to_bytes",
    },

    "float": {
        "as_integer_ratio", "is_integer",
    },
}


def module_name_from_path(relative_path: str) -> str:
    """根据文件路径生成 Python 模块名称。"""

    parts = list(Path(relative_path).with_suffix("").parts)

    if parts and parts[-1] == "__init__":
        parts.pop()

    return ".".join(parts)


def module_file(
    root: Path,
    module_name: str,
) -> str | None:
    """查找项目模块对应的 Python 文件。"""

    if not module_name:
        return None

    module_path = root.joinpath(
        *module_name.split(".")
    )

    # 1. 查找普通 Python 包
    package_init = module_path / "__init__.py"

    if package_init.is_file():
        return package_init.relative_to(root).as_posix()

    # 2. 查找类型存根包
    package_stub = module_path / "__init__.pyi"

    if package_stub.is_file():
        return package_stub.relative_to(root).as_posix()

    # 3. 查找普通 Python 模块
    python_file = module_path.with_suffix(".py")

    if python_file.is_file():
        return python_file.relative_to(root).as_posix()

    # 4. 查找类型存根模块
    stub_file = module_path.with_suffix(".pyi")

    if stub_file.is_file():
        return stub_file.relative_to(root).as_posix()

    return None


def resolve_import_base(
    node: ast.ImportFrom,
    relative_path: str,
) -> str:
    """解析绝对导入和相对导入的模块路径。"""

    if node.level == 0:
        return node.module or ""

    current_module = module_name_from_path(
        relative_path
    )

    if Path(relative_path).name in {
        "__init__.py",
        "__init__.pyi",
    }:
        package = current_module
    else:
        package = current_module.rpartition(".")[0]

    if not package:
        return node.module or ""

    relative_name = (
        "." * node.level + (node.module or "")
    )

    try:
        return resolve_name(
            relative_name,
            package,
        )
    except (ImportError, ValueError):
        return ""



def _empty_import_info() -> dict:
    """创建空的导入信息。"""

    return {
        "module_aliases": {},
        "symbol_aliases": {},
        "imported_module_paths": set(),

        # 保存条件分支中同一个别名对应的多个可能模块
        "possible_module_aliases": {},
    }



class _ImportCollector(ast.NodeVisitor):
    """收集当前作用域内的 import 语句。"""

    def __init__(
        self,
        relative_path: str,
        root: Path,
    ):
        self.relative_path = relative_path
        self.root = root
        self.info = _empty_import_info()

    def visit_Import(self, node: ast.Import):
        """处理普通 import 语句。"""

        _apply_import_statement(
            self.info,
            node,
            self.relative_path,
            self.root,
        )

    def visit_ImportFrom(self, node: ast.ImportFrom):
        """处理 from ... import ... 语句。"""

        _apply_import_statement(
            self.info,
            node,
            self.relative_path,
            self.root,
        )

    def visit_If(self, node: ast.If):
        """分别分析 if 和 else 分支，并合并导入状态。"""

        # 1. 分析条件表达式
        self.visit(node.test)

        # 2. 保存进入分支前的导入状态
        original_state = _copy_import_info(
            self.info
        )

        # 3. 分析 if 分支
        self.info = _copy_import_info(
            original_state
        )

        for statement in node.body:
            self.visit(statement)

        body_state = _copy_import_info(
            self.info
        )

        # 4. 恢复原始状态，分析 else 分支
        self.info = _copy_import_info(
            original_state
        )

        for statement in node.orelse:
            self.visit(statement)

        else_state = _copy_import_info(
            self.info
        )

        # 5. 没有 else 时，需要考虑 if 条件不成立的情况
        if not node.orelse:
            else_state = original_state

        # 6. 合并两条分支的导入信息
        self.info = _merge_import_info_states(
            [
                body_state,
                else_state,
            ]
        )

    # 不进入嵌套函数和类，避免混淆不同作用域的导入
    def visit_FunctionDef(self, node):
        pass

    def visit_AsyncFunctionDef(self, node):
        pass

    def visit_ClassDef(self, node):
        pass


def _collect_import_info_from_nodes(
    nodes: list[ast.stmt],
    relative_path: str,
    root: Path,
) -> dict:
    """从指定语句列表中收集当前作用域的导入信息。"""

    collector = _ImportCollector(
        relative_path,
        root,
    )

    for node in nodes:
        collector.visit(node)

    return collector.info


def collect_import_info(
    tree: ast.Module,
    relative_path: str,
    root: Path,
) -> dict:
    """提取模块级导入关系。"""

    return _collect_import_info_from_nodes(
        tree.body,
        relative_path,
        root,
    )


def collect_scoped_import_info(
    tree: ast.Module,
    relative_path: str,
    root: Path,
) -> dict:
    """分别提取各个函数作用域中的导入关系。"""

    scoped_imports = {}

    def visit_nested_definitions(
        node: ast.AST,
        scope: list[str],
    ):

        if isinstance(
            node,
            (ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            qualified_name = ".".join(
                scope + [node.name]
            )

            scoped_imports[qualified_name] = (
                _collect_import_info_from_nodes(
                    node.body,
                    relative_path,
                    root,
                )
            )

            nested_scope = scope + [node.name]

            for statement in node.body:
                visit_nested_definitions(
                    statement,
                    nested_scope,
                )

            return

        if isinstance(node, ast.ClassDef):

            nested_scope = scope + [node.name]

            for statement in node.body:
                visit_nested_definitions(
                    statement,
                    nested_scope,
                )

            return

        for child in ast.iter_child_nodes(node):
            visit_nested_definitions(
                child,
                scope,
            )

    for statement in tree.body:
        visit_nested_definitions(
            statement,
            [],
        )

    return scoped_imports



def get_call_import_info(
    file_import_info: dict | None,
    call: dict,
) -> dict:
    """合并模块级和当前函数作用域的导入信息。"""

    if file_import_info is None:
        return _empty_import_info()

    # 复制模块级导入信息
    merged = _copy_import_info(
        file_import_info
    )

    scoped_imports = file_import_info.get(
        "scoped_imports",
        {},
    )

    # 从外层函数到内层函数依次合并
    for scope_name in call.get(
        "caller_function_scopes",
        [],
    ):

        raw_local_info = scoped_imports.get(
            scope_name
        )

        if raw_local_info is None:
            continue

        local_info = _copy_import_info(
            raw_local_info
        )

        # 1. 合并局部模块别名
        for name, target in local_info[
            "module_aliases"
        ].items():

            merged["symbol_aliases"].pop(
                name,
                None,
            )

            merged["module_aliases"][name] = target

            merged["possible_module_aliases"][name] = (
                set(
                    local_info[
                        "possible_module_aliases"
                    ].get(
                        name,
                        {target},
                    )
                )
            )

        # 2. 合并局部符号别名
        for name, target in local_info[
            "symbol_aliases"
        ].items():

            merged["module_aliases"].pop(
                name,
                None,
            )

            merged["possible_module_aliases"].pop(
                name,
                None,
            )

            merged["symbol_aliases"][name] = target

        # 3. 合并条件分支中的多个可能模块
        for name, targets in local_info.get(
            "possible_module_aliases",
            {},
        ).items():

            # 已经作为确定模块或符号处理的别名不重复处理
            if (
                name in local_info["module_aliases"]
                or name in local_info["symbol_aliases"]
            ):
                continue

            # 保留外层已有的可能目标，并加入当前作用域的目标
            merged["possible_module_aliases"].setdefault(
                name,
                set(),
            ).update(targets)

        # 4. 合并已导入的模块路径
        merged["imported_module_paths"].update(
            local_info["imported_module_paths"]
        )

    return merged


def _copy_import_info(import_info: dict | None) -> dict:
    """复制导入信息，避免不同调用点共享可变状态。"""

    if import_info is None:
        return _empty_import_info()

    module_aliases = dict(
        import_info.get("module_aliases", {})
    )

    possible_module_aliases = {
        name: set(targets)
        for name, targets in import_info.get(
            "possible_module_aliases",
            {},
        ).items()
    }

    # 兼容原有的单一模块别名
    for name, target in module_aliases.items():
        possible_module_aliases.setdefault(
            name,
            set(),
        ).add(target)

    return {
        "module_aliases": module_aliases,

        "symbol_aliases": dict(
            import_info.get("symbol_aliases", {})
        ),

        "imported_module_paths": set(
            import_info.get(
                "imported_module_paths",
                set(),
            )
        ),

        "possible_module_aliases": (
            possible_module_aliases
        ),
    }

def _apply_import_statement(
    import_info: dict,
    node: ast.Import | ast.ImportFrom,
    relative_path: str,
    root: Path,
):
    """根据当前 import 语句更新导入状态。"""

    possible_aliases = import_info.setdefault(
        "possible_module_aliases",
        {},
    )

    if isinstance(node, ast.Import):

        for alias in node.names:

            if alias.asname:
                local_name = alias.asname
                target_module = alias.name

            else:
                import_info["imported_module_paths"].add(
                    alias.name
                )

                local_name = alias.name.split(".")[0]
                target_module = local_name

            import_info["symbol_aliases"].pop(
                local_name,
                None,
            )

            import_info["module_aliases"][
                local_name
            ] = target_module

            # 普通导入时，当前别名只有一个确定目标
            possible_aliases[local_name] = {
                target_module
            }

    elif isinstance(node, ast.ImportFrom):

        base_module = resolve_import_base(
            node,
            relative_path,
        )

        for alias in node.names:

            if alias.name == "*":
                continue

            local_name = alias.asname or alias.name

            target_module = (
                f"{base_module}.{alias.name}"
                if base_module
                else alias.name
            )

            if module_file(root, target_module):

                import_info["symbol_aliases"].pop(
                    local_name,
                    None,
                )

                import_info["module_aliases"][
                    local_name
                ] = target_module

                possible_aliases[local_name] = {
                    target_module
                }

            else:

                import_info["module_aliases"].pop(
                    local_name,
                    None,
                )

                possible_aliases.pop(
                    local_name,
                    None,
                )

                import_info["symbol_aliases"][
                    local_name
                ] = (
                    base_module,
                    alias.name,
                )


def _collect_local_import_names(
    nodes: list[ast.stmt],
) -> set[str]:
    """收集当前函数作用域内所有局部导入名称。"""

    names = set()

    class LocalImportCollector(ast.NodeVisitor):

        def visit_FunctionDef(self, node):
            # 不进入嵌套函数
            pass

        def visit_AsyncFunctionDef(self, node):
            # 不进入嵌套异步函数
            pass

        def visit_ClassDef(self, node):
            # 不进入嵌套类
            pass

        def visit_Import(self, node):
            for alias in node.names:
                local_name = (
                    alias.asname
                    or alias.name.split(".")[0]
                )
                names.add(local_name)

        def visit_ImportFrom(self, node):
            for alias in node.names:
                if alias.name == "*":
                    continue

                local_name = (
                    alias.asname or alias.name
                )
                names.add(local_name)

    collector = LocalImportCollector()

    for statement in nodes:
        collector.visit(statement)

    return names


def _merge_import_info_states(
    states: list[dict],
) -> dict:
    """合并不同执行路径中的导入信息。"""

    if not states:
        return _empty_import_info()

    merged = _copy_import_info(states[0])

    # 1. 确定性模块别名仍然采用交集
    for state in states[1:]:

        merged["module_aliases"] = {
            key: value
            for key, value in merged["module_aliases"].items()
            if state["module_aliases"].get(key) == value
        }

        merged["symbol_aliases"] = {
            key: value
            for key, value in merged["symbol_aliases"].items()
            if state["symbol_aliases"].get(key) == value
        }

        merged["imported_module_paths"].intersection_update(
            state["imported_module_paths"]
        )

    # 2. 条件分支中的模块别名采用并集
    possible_aliases = {}

    for state in states:

        state_aliases = state.get(
            "possible_module_aliases",
            {},
        )

        for name, targets in state_aliases.items():

            possible_aliases.setdefault(
                name,
                set(),
            ).update(targets)

        # 兼容没有 possible_module_aliases 的旧状态
        for name, target in state.get(
            "module_aliases",
            {},
        ).items():

            possible_aliases.setdefault(
                name,
                set(),
            ).add(target)

    merged["possible_module_aliases"] = (
        possible_aliases
    )

    return merged

class CallCollector(ast.NodeVisitor):
    """提取函数调用，并记录调用发生时的导入状态。"""

    def __init__(
        self,
        import_info: dict | None = None,
        relative_path: str = "",
        root: Path | None = None,
    ):
        self.calls = []

        self.import_info = _copy_import_info(
            import_info
        )

        self.relative_path = relative_path
        self.root = root

    def visit_Import(self, node: ast.Import):

        if self.root is not None:
            _apply_import_statement(
                self.import_info,
                node,
                self.relative_path,
                self.root,
            )

    def visit_ImportFrom(self, node: ast.ImportFrom):

        if self.root is not None:
            _apply_import_statement(
                self.import_info,
                node,
                self.relative_path,
                self.root,
            )

    def visit_If(self, node: ast.If):
        """分别分析 if 和 else，避免不同分支的导入互相覆盖。"""

        self.visit(node.test)

        original = _copy_import_info(
            self.import_info
        )

        self.import_info = _copy_import_info(
            original
        )

        for statement in node.body:
            self.visit(statement)

        body_state = _copy_import_info(
            self.import_info
        )

        self.import_info = _copy_import_info(
            original
        )

        for statement in node.orelse:
            self.visit(statement)

        else_state = _copy_import_info(
            self.import_info
        )

        if not node.orelse:
            else_state = original

        self.import_info = _merge_import_info_states(
            [body_state, else_state]
        )

    def visit_Call(self, node: ast.Call):

        call_name = get_call_name(node.func)

        if call_name:

            receiver = (
                node.func.value
                if isinstance(node.func, ast.Attribute)
                else None
            )

            self.calls.append({
                "call_name": call_name,

                "is_attribute_call": isinstance(
                    node.func,
                    ast.Attribute,
                ),

                "target_name": call_name.split(".")[-1],

                "receiver_name": (
                    get_root_name(receiver)
                    if receiver is not None
                    else None
                ),

                "receiver_path": (
                    get_call_name(receiver)
                    if receiver is not None
                    else None
                ),

                "_receiver_node": receiver,

                "_call_node": node,

                # 保存当前调用点的导入状态
                "_import_info": _copy_import_info(
                    self.import_info
                ),

                "lineno": node.lineno,
            })

        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        pass

    def visit_AsyncFunctionDef(self, node):
        pass

    def visit_ClassDef(self, node):
        pass


class DefinitionCollector(ast.NodeVisitor):
    """提取函数、类及其调用关系。"""

    def __init__(
        self,
        relative_path: str,
        module_variable_types: dict[str, str] | None = None,
        function_return_types: dict[str, str] | None = None,
        function_return_item_types: dict[str, str] | None = None,
        class_field_types: dict[str, dict[str, str]] | None = None,
        class_field_item_types: dict[tuple[str, str], str] | None = None,
        file_import_info: dict | None = None,
        root: Path | None = None,
    ):

        self.file_import_info = (
                file_import_info or _empty_import_info()
        )
        self.root = root
        self.relative_path = relative_path
        self.module_variable_types = dict(
            module_variable_types or {}
        )
        self.function_return_types = dict(
            function_return_types or {}
        )
        self.function_return_item_types = dict(
            function_return_item_types or {}
        )
        self.class_field_types = dict(class_field_types or {})
        self.class_field_item_types = dict(
            class_field_item_types or {}
        )

        self.definitions = []
        self.call_sites = []

        self.scope = []
        self.class_stack = []
        self.class_instance_type_scopes = []

        # 当前函数的嵌套作用域
        self.function_scope_stack = []

        # 保存外层到内层作用域的变量类型信息
        self.variable_type_scopes = []

    def visit_ClassDef(self, node: ast.ClassDef):
        qualified_name = ".".join(
            self.scope + [node.name]
        )

        self.definitions.append({
            "kind": "class",
            "name": node.name,
            "qualified_name": qualified_name,
            "file": self.relative_path,
            "lineno": node.lineno,
            "end_lineno": node.end_lineno,
            "base_names": [
                get_call_name(base)
                for base in node.bases
                if get_call_name(base)
            ],
        })

        # 预先收集类中 self.xxx / cls.xxx 的赋值类型。
        # 这样其他实例方法也能使用 __init__ 中建立的属性类型。
        class_instance_types = {}

        for statement in node.body:
            if isinstance(
                statement,
                (ast.FunctionDef, ast.AsyncFunctionDef),
            ):

                method_qualified_name = ".".join(
                    self.scope + [node.name, statement.name]
                )

                method_import_info = get_call_import_info(
                    self.file_import_info,
                    {
                        "caller_function_scopes": (
                                self.function_scope_stack
                                + [method_qualified_name]
                        )
                    },
                )

                method_types = _collect_variable_types(
                    statement.body,
                    statement.args,
                    class_instance_types,
                    self.function_return_types,
                    self.function_return_item_types,
                    self.class_field_types,
                    self.class_field_item_types,
                    import_info=method_import_info,
                )

                for name, type_name in method_types.items():
                    if name.startswith(("self.", "cls.")):
                        class_instance_types[name] = type_name

        self.scope.append(node.name)
        self.class_stack.append(node.name)
        self.class_instance_type_scopes.append(
            class_instance_types
        )

        for statement in node.body:
            self.visit(statement)

        self.class_instance_type_scopes.pop()
        self.class_stack.pop()
        self.scope.pop()

    def _visit_function(self, node):
        qualified_name = ".".join(
            self.scope + [node.name]
        )

        current_class = (
            self.class_stack[-1]
            if (
                    self.class_stack
                    and self.scope
                    and self.scope[-1] == self.class_stack[-1]
            )
            else None
        )

        self.definitions.append({
            "kind": "function",
            "name": node.name,
            "qualified_name": qualified_name,
            "file": self.relative_path,
            "lineno": node.lineno,
            "end_lineno": node.end_lineno,
            "parent_class": current_class,
            "is_async": isinstance(
                node,
                ast.AsyncFunctionDef,
            ),
        })

        # 合并模块、外层函数和当前类的实例属性类型
        merged_types = dict(self.module_variable_types)

        for outer_types in self.variable_type_scopes:
            merged_types.update(outer_types)

        if self.class_instance_type_scopes:
            merged_types.update(
                self.class_instance_type_scopes[-1]
            )

        if current_class:
            merged_types.setdefault("self", current_class)
            merged_types.setdefault("cls", current_class)

        # 保存当前函数中每个调用对应的接收对象类型
        call_receiver_types = {}

        # 保存每个调用点发生时的完整变量类型
        call_variable_types = {}

        function_import_info = get_call_import_info(
            self.file_import_info,
            {
                "caller_function_scopes": (
                        self.function_scope_stack + [qualified_name]
                )
            },
        )

        merged_types = _collect_variable_types(
            node.body,
            node.args,
            merged_types,
            self.function_return_types,
            self.function_return_item_types,
            self.class_field_types,
            self.class_field_item_types,
            import_info=function_import_info,
            call_receiver_types=call_receiver_types,
            call_variable_types=call_variable_types,
        )



        # 参数处理会清除同名外层变量，因此在这里补充实例类型。
        if current_class:
            merged_types.setdefault("self", current_class)
            merged_types.setdefault("cls", current_class)

        self.function_scope_stack.append(
            qualified_name
        )

        self.variable_type_scopes.append(
            merged_types
        )

        # 获取当前函数外层作用域的导入信息
        parent_import_info = get_call_import_info(
            self.file_import_info,
            {
                "caller_function_scopes": (
                    self.function_scope_stack[:-1]
                )
            },
        )

        # 收集当前函数作用域中的局部导入名称
        local_import_names = _collect_local_import_names(
            node.body
        )

        # 当前函数存在局部导入的名称不能继承外层同名别名
        for name in local_import_names:
            parent_import_info["module_aliases"].pop(
                name,
                None,
            )

            parent_import_info["symbol_aliases"].pop(
                name,
                None,
            )

            parent_import_info["possible_module_aliases"].pop(
                name,
                None,
            )

        # 使用清理后的外层导入信息分析当前函数
        collector = CallCollector(
            import_info=parent_import_info,
            relative_path=self.relative_path,
            root=self.root,
        )

        for statement in node.body:
            collector.visit(statement)

        for call in collector.calls:
            call_data = dict(call)
            receiver_node = call_data.pop(
                "_receiver_node",
                None,
            )

            # 提前记录是否为零参数 super() 调用。
            is_zero_arg_super_call = (
                    isinstance(receiver_node, ast.Call)
                    and isinstance(receiver_node.func, ast.Name)
                    and receiver_node.func.id == "super"
                    and not receiver_node.args
                    and not receiver_node.keywords
            )

            call_node = call_data.pop(
                "_call_node",
                None,
            )

            call_import_info = call_data.pop(
                "_import_info",
                None,
            )

            # 获取当前调用点发生时的变量类型
            call_site_variable_types = (
                call_variable_types.get(
                    id(call_node),
                    merged_types,
                )
                if call_node is not None
                else merged_types
            )

            # 优先使用 AST 遍历过程中记录的类型
            receiver_type = (
                call_receiver_types.get(id(call_node))
                if call_node is not None
                else None
            )

            # 如果没有记录到，再使用原来的方式推断
            if receiver_type is None:
                receiver_type = _infer_expression_type(
                    receiver_node,
                    call_site_variable_types,
                    self.function_return_types,
                    self.class_field_types,
                )

            if receiver_type is None:
                receiver_type = call_site_variable_types.get(
                    call_data.get("receiver_path")
                )

            if receiver_type is None:
                receiver_type = call_site_variable_types.get(
                    call_data.get("receiver_name")
                )

            call_data["receiver_type"] = receiver_type

            call_data["_is_zero_arg_super_call"] = (
                is_zero_arg_super_call
            )

            self.call_sites.append({
                **call_data,

                "_caller_import_info": call_import_info,
                "caller_file": self.relative_path,
                "caller_name": node.name,
                "caller_class": current_class,
                "caller_qualified_name": qualified_name,
                "caller_function_scopes": list(
                    self.function_scope_stack
                ),
                "caller_variable_types": dict(
                    call_site_variable_types
                ),
            })

        # 继续分析嵌套函数
        self.scope.append(node.name)

        for statement in node.body:
            self.visit(statement)

        self.scope.pop()

        self.variable_type_scopes.pop()
        self.function_scope_stack.pop()

    def visit_FunctionDef(self, node):
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node):
        self._visit_function(node)


def resolve_module_paths(
    prefix: str,
    import_info: dict,
    root: Path,
) -> list[str]:
    """解析调用前缀对应的所有可能模块。"""

    module_aliases = import_info.get(
        "module_aliases",
        {},
    )

    possible_aliases = import_info.get(
        "possible_module_aliases",
        {},
    )

    imported_paths = import_info.get(
        "imported_module_paths",
        set(),
    )

    results = []

    def add_module(module_path):

        if module_path and module_path not in results:
            results.append(module_path)

    # 1. 确定的模块别名
    if prefix in module_aliases:
        add_module(module_aliases[prefix])

    # 2. 条件分支中的多个可能模块
    for module_path in sorted(
        possible_aliases.get(prefix, set())
    ):
        add_module(module_path)

    # 3. 已导入的模块路径
    if prefix in imported_paths:
        add_module(prefix)

    # 4. 完整模块路径调用
    for imported_path in imported_paths:

        if prefix.startswith(imported_path + "."):

            if module_file(root, prefix):
                add_module(prefix)

    return results

def resolve_module_path(
    prefix: str,
    import_info: dict,
    root: Path,
) -> str | None:
    """解析唯一确定的模块路径。"""

    paths = resolve_module_paths(
        prefix,
        import_info,
        root,
    )

    if len(paths) == 1:
        return paths[0]

    return None

KNOWN_EXTERNAL_TYPE_NAMES = {
    "Path",
    "PurePath",
    "PosixPath",
    "WindowsPath",
    "Pattern",
    "Match",
    "Session",
    "AsyncSession",
    "Query",
}


def _resolve_class_type(
    type_name: str | None,
    call: dict,
    definitions_by_name: dict,
    import_info: dict,
    root: Path,
) -> tuple[list[dict], bool]:
    """
    根据变量类型查找项目内的类定义。

    返回值第二项表示该类型是否来自外部依赖。
    """

    if not type_name:
        return [], False

    short_name = type_name.rsplit(".", 1)[-1]

    # 处理 models.User 这类模块限定类型
    if "." in type_name:
        prefix = type_name.rsplit(".", 1)[0]
        target_module = resolve_module_path(
            prefix,
            import_info,
            root,
        )

        if target_module:
            target_file = module_file(root, target_module)

            if target_file is None:
                return [], True

            candidates = [
                item
                for item in definitions_by_name[short_name]
                if (
                    item["kind"] == "class"
                    and item["file"] == target_file
                )
            ]

            if candidates:
                return candidates, False

    # 处理 from xxx import User
    symbol_alias = import_info["symbol_aliases"].get(
        type_name
    )

    if symbol_alias:
        base_module, original_name = symbol_alias
        target_file = module_file(root, base_module)

        if target_file is None:
            return [], True

        candidates = [
            item
            for item in definitions_by_name[original_name]
            if (
                item["kind"] == "class"
                and item["file"] == target_file
            )
        ]

        if not candidates:
            # 兼容通过包 __init__.py 重新导出的类
            candidates = [
                item
                for item in definitions_by_name[original_name]
                if item["kind"] == "class"
            ]

        return candidates, False

    # 当前文件中定义的类
    local_candidates = [
        item
        for item in definitions_by_name[short_name]
        if (
            item["kind"] == "class"
            and item["file"] == call["caller_file"]
        )
    ]

    if local_candidates:
        return local_candidates, False

    # 只有全项目存在唯一同名类时才进行兜底匹配
    all_candidates = [
        item
        for item in definitions_by_name[short_name]
        if item["kind"] == "class"
    ]

    if len(all_candidates) == 1:
        return all_candidates, False

    if len(all_candidates) > 1:
        return [], False

    # 识别已知的外部类型
    if short_name in KNOWN_EXTERNAL_TYPE_NAMES:
        return [], True

    return [], False


def _class_has_external_base(
    class_definition: dict,
    definitions_by_name: dict,
    visited: set[tuple[str, str]] | None = None,
) -> bool:
    """
    判断类是否直接或间接继承了项目外部的基类。

    如果基类名称在项目中找不到对应类定义，则按外部基类处理。
    """

    if visited is None:
        visited = set()

    identity = (
        class_definition["file"],
        class_definition["qualified_name"],
    )

    if identity in visited:
        return False

    visited.add(identity)

    for base_name in class_definition.get("base_names", []):
        short_name = base_name.rsplit(".", 1)[-1]

        project_bases = [
            item
            for item in definitions_by_name.get(short_name, [])
            if item["kind"] == "class"
        ]

        if not project_bases:
            return True

        if any(
            _class_has_external_base(
                base_definition,
                definitions_by_name,
                visited,
            )
            for base_definition in project_bases
        ):
            return True

    return False


def _find_inherited_methods(
    class_definition: dict,
    method_name: str,
    definitions_by_name: dict,
    visited: set[tuple[str, str]] | None = None,
) -> list[dict]:
    """沿项目内继承关系查找父类中定义的方法。"""

    if visited is None:
        visited = set()

    identity = (
        class_definition["file"],
        class_definition["qualified_name"],
    )

    if identity in visited:
        return []

    visited.add(identity)

    for base_name in class_definition.get("base_names", []):
        short_name = base_name.rsplit(".", 1)[-1]

        base_candidates = [
            item
            for item in definitions_by_name.get(short_name, [])
            if item["kind"] == "class"
        ]

        # 同名基类优先选择当前文件中的定义。
        same_file_candidates = [
            item
            for item in base_candidates
            if item["file"] == class_definition["file"]
        ]

        if len(same_file_candidates) == 1:
            base_candidates = same_file_candidates
        elif len(base_candidates) != 1:
            continue

        for base_definition in base_candidates:
            methods = [
                item
                for item in definitions_by_name.get(method_name, [])
                if (
                    item["kind"] == "function"
                    and item["file"] == base_definition["file"]
                    and item.get("parent_class")
                    == base_definition["name"]
                )
            ]

            if methods:
                return methods

            inherited = _find_inherited_methods(
                base_definition,
                method_name,
                definitions_by_name,
                visited,
            )

            if inherited:
                return inherited

    return []


def resolve_call_targets(
    call: dict,
    definitions_by_name: dict,
    import_info: dict,
    root: Path,
) -> tuple[list[dict], str]:
    """根据导入关系、变量类型和作用域解析调用目标。"""

    call_name = call["call_name"]
    target_name = call["target_name"]

    # SQLAlchemy Session 工厂调用
    if call_name in KNOWN_SESSION_FACTORIES:
        return [], "external_factory"

    # 1. 处理属性调用
    is_attribute_call = call.get(
        "is_attribute_call",
        "." in call_name,
    )

    if is_attribute_call:

        # 特殊处理零参数 super().method() 调用
        if call.get("_is_zero_arg_super_call"):

            caller_class = call.get("caller_class")
            caller_file = call.get("caller_file")

            if caller_class:
                current_class_candidates = [
                    item
                    for item in definitions_by_name.get(
                        caller_class, []
                    )
                    if (
                            item["kind"] == "class"
                            and item["file"] == caller_file
                    )
                ]

                for class_definition in current_class_candidates:
                    inherited_candidates = (
                        _find_inherited_methods(
                            class_definition,
                            target_name,
                            definitions_by_name,
                        )
                    )

                    if inherited_candidates:
                        return (
                            inherited_candidates,
                            "inherited_method",
                        )
            caller_class = call.get("caller_class")
            caller_file = call.get("caller_file")

            if caller_class:
                current_class_candidates = [
                    item
                    for item in definitions_by_name.get(
                        caller_class, []
                    )
                    if (
                        item["kind"] == "class"
                        and item["file"] == caller_file
                    )
                ]

                for class_definition in current_class_candidates:
                    inherited_candidates = (
                        _find_inherited_methods(
                            class_definition,
                            target_name,
                            definitions_by_name,
                        )
                    )

                    if inherited_candidates:
                        return (
                            inherited_candidates,
                            "inherited_method",
                        )


        # 处理接收对象是复杂表达式的调用
        # 例如 text[:1].isupper() 和 "\n".join(lines)
        if "." not in call_name:

            receiver_type = call.get("receiver_type")

            variable_types = call.get(
                "caller_variable_types",
                {},
            )

            if receiver_type is None:
                receiver_type = variable_types.get(
                    call.get("receiver_path")
                )

            if receiver_type is None:
                receiver_type = variable_types.get(
                    call.get("receiver_name")
                )

            # 优先识别 Python 内置类型的方法
            if (
                    receiver_type in BUILTIN_METHODS
                    and target_name in BUILTIN_METHODS[receiver_type]
            ):
                return [], "builtin_method"

            # 识别已知外部对象的方法
            if target_name in KNOWN_EXTERNAL_METHODS.get(
                    receiver_type,
                    set(),
            ):
                return [], "external_instance_method"

            # 再识别其他已知标准库对象的方法
            if (receiver_type, target_name) in CALL_RETURN_TYPES:
                return [], "external_instance_method"

            return [], "unresolved_attribute_call"

        prefix = call_name.rsplit(".", 1)[0]
        receiver_name = call.get("receiver_name")

        # self.xxx() 和 cls.xxx()，同时检查项目内父类和外部父类。
        if prefix in {"self", "cls"}:
            caller_class = call.get("caller_class")

            if caller_class:
                class_candidates = [
                    item
                    for item in definitions_by_name.get(
                        caller_class, []
                    )
                    if (
                        item["kind"] == "class"
                        and item["file"] == call["caller_file"]
                    )
                ]

                candidates = [
                    item
                    for item in definitions_by_name.get(
                        target_name, []
                    )
                    if (
                        item["kind"] == "function"
                        and item["file"] == call["caller_file"]
                        and item.get("parent_class") == caller_class
                    )
                ]

                if candidates:
                    return candidates, "same_class_method"

                inherited_candidates = []

                for class_definition in class_candidates:
                    inherited_candidates.extend(
                        _find_inherited_methods(
                            class_definition,
                            target_name,
                            definitions_by_name,
                        )
                    )

                if inherited_candidates:
                    return inherited_candidates, "inherited_method"

                if any(
                    _class_has_external_base(
                        class_definition,
                        definitions_by_name,
                    )
                    for class_definition in class_candidates
                ):
                    return [], "external_instance_method"

                return [], "unresolved_instance_method"

        # 2. 根据变量类型解析实例方法
        variable_types = call.get(
            "caller_variable_types",
            {},
        )

        receiver_type = call.get("receiver_type")

        if receiver_type is None:
            receiver_type = variable_types.get(
                call.get("receiver_path")
            )

        if receiver_type is None:
            receiver_type = variable_types.get(
                receiver_name
            )

        # 优先识别 Python 内置类型的方法
        if receiver_type in BUILTIN_METHODS:
            if target_name in BUILTIN_METHODS[receiver_type]:
                return [], "builtin_method"

        # 识别已知外部对象的方法
        if target_name in KNOWN_EXTERNAL_METHODS.get(
                receiver_type,
                set(),
        ):
            return [], "external_instance_method"

        # 再识别其他已知标准库对象的方法
        if (receiver_type, target_name) in CALL_RETURN_TYPES:
            return [], "external_instance_method"

        if receiver_type:
            class_candidates, is_external = _resolve_class_type(
                receiver_type,
                call,
                definitions_by_name,
                import_info,
                root,
            )

            if class_candidates:
                # TypedDict 本质上是字典结构
                is_typed_dict = any(
                    any(
                        base.rsplit(".", 1)[-1] == "TypedDict"
                        for base in class_definition.get(
                            "base_names", []
                        )
                    )
                    for class_definition in class_candidates
                )

                if (
                    is_typed_dict
                    and target_name in BUILTIN_METHODS["dict"]
                ):
                    return [], "builtin_method"

                method_candidates = []

                for class_definition in class_candidates:
                    method_candidates.extend([
                        item
                        for item in definitions_by_name[target_name]
                        if (
                            item["kind"] == "function"
                            and item["file"] == class_definition["file"]
                            and item.get("parent_class")
                            == class_definition["name"]
                        )
                    ])

                if method_candidates:
                    return method_candidates, "instance_method"

                # 查找项目内父类继承的方法
                inherited_candidates = []

                for class_definition in class_candidates:
                    inherited_candidates.extend(
                        _find_inherited_methods(
                            class_definition,
                            target_name,
                            definitions_by_name,
                        )
                    )

                if inherited_candidates:
                    return inherited_candidates, "inherited_method"

                # 判断是否继承外部框架基类
                if any(
                    _class_has_external_base(
                        class_definition,
                        definitions_by_name,
                    )
                    for class_definition in class_candidates
                ):
                    return [], "external_instance_method"

                return [], "unresolved_instance_method"

            if is_external:
                return [], "external_instance_method"

        # 3. from external_module import object 后的对象方法
        if receiver_name in import_info["symbol_aliases"]:
            base_module, _ = import_info["symbol_aliases"][
                receiver_name
            ]

            if module_file(root, base_module) is None:
                return [], "external_import_method"

        # 4. 模块别名调用，支持多个可能的导入目标

        target_modules = resolve_module_paths(
            prefix,
            import_info,
            root,
        )

        if target_modules:

            candidates = []

            has_project_module = False
            has_external_module = False

            for target_module in target_modules:

                target_file = module_file(
                    root,
                    target_module,
                )

                if target_file is None:
                    has_external_module = True
                    continue

                has_project_module = True

                candidates.extend(
                    item
                    for item in definitions_by_name.get(
                        target_name,
                        [],
                    )
                    if item["file"] == target_file
                )

            if candidates:

                # 多个可能模块表示条件导入
                if len(target_modules) > 1:
                    return candidates, "conditional_imported_module"

                return candidates, "imported_module"

            if has_project_module:
                return [], "project_module_no_matching_definition"

            if has_external_module:
                return [], "external_module"

        # 5. 类属性调用，例如 Model.column.asc()
        # 支持跨文件导入的项目类。

        class_candidates, is_external = _resolve_class_type(
            receiver_name,
            call,
            definitions_by_name,
            import_info,
            root,
        )

        if class_candidates:

            # 优先检查项目类自身定义的方法
            class_methods = []

            for class_definition in class_candidates:
                class_methods.extend([
                    item
                    for item in definitions_by_name[target_name]
                    if (
                            item["kind"] == "function"
                            and item["file"] == class_definition["file"]
                            and item.get("parent_class")
                            == class_definition["name"]
                    )
                ])

            if class_methods:
                return class_methods, "class_method"

            # 判断项目类是否继承外部框架基类
            if any(
                    _class_has_external_base(
                        class_definition,
                        definitions_by_name,
                    )
                    for class_definition in class_candidates
            ):
                return [], "external_class_attribute_call"

            return [], "unresolved_class_attribute_call"

        if is_external:
            return [], "external_class_attribute_call"

        return [], "unresolved_attribute_call"

    # 6. 处理 from module import function / Class
    symbol_aliases = import_info["symbol_aliases"]

    if call_name in symbol_aliases:

        base_module, original_name = (
            symbol_aliases[call_name]
        )

        target_file = module_file(
            root,
            base_module,
        )

        if target_file:

            candidates = [
                item
                for item in definitions_by_name[original_name]
                if item["file"] == target_file
            ]

            if candidates:
                return candidates, "direct_import"

            # 兼容包 __init__.py 重新导出的项目内定义
            candidates = definitions_by_name[original_name]

            if len(candidates) == 1:
                return candidates, "direct_import"

            return [], "project_import_no_matching_definition"

        return [], "external_import"

    # 7. 优先查找当前词法作用域中的定义
    same_file_candidates = [
        item
        for item in definitions_by_name[target_name]
        if item["file"] == call["caller_file"]
    ]

    caller_scopes = call.get(
        "caller_function_scopes",
        [],
    )

    for scope_name in reversed(caller_scopes):

        expected_name = (
            f"{scope_name}.{target_name}"
        )

        lexical_candidates = [
            item
            for item in same_file_candidates
            if item["qualified_name"] == expected_name
        ]

        if lexical_candidates:
            return lexical_candidates, "same_scope"

    # 8. 匹配当前文件的模块级定义
    module_candidates = [
        item
        for item in same_file_candidates
        if (
            item["qualified_name"] == target_name
            and item["kind"] in {"function", "class"}
            and item.get("parent_class") is None
        )
    ]

    if len(module_candidates) == 1:
        return module_candidates, "same_file"

    if len(module_candidates) > 1:
        return module_candidates, "ambiguous_same_file"

    # 9. 全项目唯一名称匹配
    all_candidates = [
        item
        for item in definitions_by_name[target_name]
        if (
            item["qualified_name"] == target_name
            and item["kind"] in {"function", "class"}
            and item.get("parent_class") is None
        )
    ]

    if len(all_candidates) == 1:
        return all_candidates, "unique_name"

    if len(all_candidates) > 1:
        return all_candidates, "ambiguous_name"

    # 10. Python 内置函数和类型
    builtin_object = getattr(
        builtins,
        call_name,
        None,
    )

    if callable(builtin_object):
        return [], "builtin"

    return [], "unresolved"


def analyze_repository_dependencies(
    repository_path: str | Path,
) -> dict:
    """扫描 Python 仓库并构建静态函数调用关系。"""

    root = Path(repository_path).expanduser().resolve()

    if not root.is_dir():
        raise NotADirectoryError(
            f"Repository path does not exist: {root}"
        )

    definitions = []
    call_sites = []
    parse_errors = []

    imports_by_file = {}
    python_file_count = 0
    parsed_files = []

    # 第一步：扫描并解析所有 Python 文件。
    # 先完成全项目扫描，后续才能利用其他文件中的函数返回值注解。
    for current_root, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name for name in dirnames
            if name not in EXCLUDED_DIRS
        ]

        dirnames.sort()
        filenames.sort()

        current_dir = Path(current_root)

        for filename in filenames:
            file_path = current_dir / filename

            if file_path.is_symlink():
                continue

            if file_path.suffix.lower() not in {
                ".py",
                ".pyi",
            }:
                continue

            relative_path = file_path.relative_to(
                root
            ).as_posix()

            try:
                source = file_path.read_text(
                    encoding="utf-8-sig",
                    errors="replace",
                )

                tree = ast.parse(
                    source,
                    filename=relative_path,
                )

            except (OSError, SyntaxError) as exc:
                parse_errors.append({
                    "file": relative_path,
                    "error": str(exc),
                })
                continue

            python_file_count += 1
            parsed_files.append((relative_path, tree))

    # 第二步：预先收集函数返回值注解。
    return_types_by_file = {}
    return_item_types_by_file = {}

    for relative_path, tree in parsed_files:
        (
            return_types_by_file[relative_path],
            return_item_types_by_file[relative_path],
        ) = _collect_function_return_types(tree)

    global_function_return_types = _merge_unique_type_maps(
        list(return_types_by_file.values())
    )

    global_function_return_item_types = _merge_unique_type_maps(
        list(return_item_types_by_file.values())
    )

    # 再进行两轮推断，以便未写返回注解的函数也能利用其他函数的返回类型。
    for _ in range(2):
        updated_return_types = {}
        updated_return_item_types = {}

        for relative_path, tree in parsed_files:
            (
                updated_return_types[relative_path],
                updated_return_item_types[relative_path],
            ) = _collect_function_return_types(
                tree,
                global_function_return_types,
                global_function_return_item_types,
            )

        return_types_by_file = updated_return_types
        return_item_types_by_file = updated_return_item_types

        global_function_return_types = _merge_unique_type_maps(
            list(return_types_by_file.values())
        )

        global_function_return_item_types = _merge_unique_type_maps(
            list(return_item_types_by_file.values())
        )

    class_field_types_by_file = {}
    class_field_item_types_by_file = {}

    for relative_path, tree in parsed_files:
        (
            class_field_types_by_file[relative_path],
            class_field_item_types_by_file[relative_path],
        ) = _collect_class_field_types(tree)

    global_class_field_types = _merge_class_field_types(
        list(class_field_types_by_file.values())
    )

    global_class_field_item_types = _merge_class_field_item_types(
        list(class_field_item_types_by_file.values())
    )

    # 第三步：收集导入关系、变量类型、函数定义和调用点。
    for relative_path, tree in parsed_files:
        file_import_info = collect_import_info(
            tree,
            relative_path,
            root,
        )

        file_import_info["scoped_imports"] = (
            collect_scoped_import_info(
                tree,
                relative_path,
                root,
            )
        )

        imports_by_file[relative_path] = file_import_info

        function_return_types = (
            _build_file_function_return_types(
                relative_path,
                file_import_info,
                root,
                return_types_by_file,
                global_function_return_types,
            )
        )

        function_return_item_types = (
            _build_file_function_return_item_types(
                relative_path,
                file_import_info,
                root,
                return_item_types_by_file,
                global_function_return_item_types,
            )
        )

        # 提取模块级变量类型。
        module_variable_types = _collect_variable_types(
            tree.body,
            function_return_types=function_return_types,
            function_return_item_types=function_return_item_types,
            class_field_types=global_class_field_types,
            class_field_item_types=global_class_field_item_types,
            import_info=file_import_info,
        )

        # 提取函数、类和函数调用。
        collector = DefinitionCollector(
            relative_path,
            module_variable_types,
            function_return_types,
            function_return_item_types,
            global_class_field_types,
            global_class_field_item_types,
            file_import_info=file_import_info,
            root=root,
        )

        collector.visit(tree)

        definitions.extend(collector.definitions)
        call_sites.extend(collector.call_sites)

        # 提取模块级调用。
        module_collector = CallCollector(
            import_info=_empty_import_info(),
            relative_path=relative_path,
            root=root,
        )

        for statement in tree.body:
            module_collector.visit(statement)

        for call in module_collector.calls:
            call_data = dict(call)
            receiver_node = call_data.pop(
                "_receiver_node",
                None,
            )

            call_import_info = call_data.pop(
                "_import_info",
                None,
            )

            receiver_type = _infer_expression_type(
                receiver_node,
                module_variable_types,
                function_return_types,
                global_class_field_types,
            )

            if receiver_type is None:
                receiver_type = module_variable_types.get(
                    call_data.get("receiver_path")
                )

            if receiver_type is None:
                receiver_type = module_variable_types.get(
                    call_data.get("receiver_name")
                )

            call_data["receiver_type"] = receiver_type

            call_sites.append({
                **call_data,

                # 保存当前模块级调用发生时的导入状态
                "_caller_import_info": call_import_info,

                "caller_file": relative_path,
                "caller_name": "<module>",
                "caller_class": None,
                "caller_qualified_name": "<module>",
                "caller_function_scopes": [],
                "caller_variable_types": dict(
                    module_variable_types
                ),
            })

    # 第二步：建立函数名称索引
    definitions_by_name = defaultdict(list)

    for definition in definitions:

        definitions_by_name[
            definition["name"]
        ].append(definition)

    # 第三步：解析函数调用目标
    for call in call_sites:

        file_import_info = imports_by_file.get(
            call["caller_file"]
        )

        # 优先使用调用点发生时保存的导入信息
        import_info = call.pop(
            "_caller_import_info",
            None,
        )

        # 兼容没有保存导入快照的调用点
        if import_info is None:
            import_info = get_call_import_info(
                file_import_info,
                call,
            )

        candidates, resolution_method = (
            resolve_call_targets(
                call,
                definitions_by_name,
                import_info,
                root,
            )
        )

        call["candidate_targets"] = [
            {
                "kind": item["kind"],
                "file": item["file"],
                "qualified_name": item["qualified_name"],
                "lineno": item["lineno"],
            }
            for item in candidates
        ]

        call["resolution_method"] = resolution_method

    # 第四步：统计分析结果
    function_count = sum(
        item["kind"] == "function"
        for item in definitions
    )

    class_count = sum(
        item["kind"] == "class"
        for item in definitions
    )

    resolved_count = sum(
        len(call["candidate_targets"]) == 1
        for call in call_sites
    )

    ambiguous_count = sum(
        len(call["candidate_targets"]) > 1
        for call in call_sites
    )

    external_count = sum(
        call["resolution_method"].startswith("external_")
        for call in call_sites
    )

    builtin_count = sum(
        call["resolution_method"] in {
            "builtin",
            "builtin_method",
        }
        for call in call_sites
    )

    unresolved_count = sum(
        (
            call["resolution_method"].startswith("unresolved")
            or call["resolution_method"].startswith("project_")
        )
        for call in call_sites
    )

    return {
        "summary": {
            "python_file_count": python_file_count,
            "definition_count": len(definitions),
            "function_count": function_count,
            "class_count": class_count,
            "call_site_count": len(call_sites),
            "resolved_call_count": resolved_count,
            "ambiguous_call_count": ambiguous_count,
            "external_call_count": external_count,
            "builtin_call_count": builtin_count,
            "unresolved_call_count": unresolved_count,
            "parse_error_file_count": len(parse_errors),
        },
        "definitions": definitions,
        "call_sites": call_sites,
        "parse_errors": parse_errors,
    }