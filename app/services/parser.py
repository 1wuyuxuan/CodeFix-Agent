
import ast


def get_function_arguments(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """提取函数的参数名称。"""

    arguments = node.args

    result = []

    result.extend(
        arg.arg for arg in arguments.posonlyargs
    )

    result.extend(
        arg.arg for arg in arguments.args
    )

    if arguments.vararg:
        result.append("*" + arguments.vararg.arg)

    result.extend(
        arg.arg for arg in arguments.kwonlyargs
    )

    if arguments.kwarg:
        result.append("**" + arguments.kwarg.arg)

    return result



def parse_python_code(source_code: str) -> dict:
    """解析 Python 源代码，提取函数、类和导入模块。"""

    try:
        tree = ast.parse(source_code)

        symbols = []
        imports = set()

        # 遍历 AST 节点
        for node in ast.walk(tree):

            # 提取类定义
            if isinstance(node, ast.ClassDef):

                symbols.append({
                    "type": "class",
                    "name": node.name,
                    "lineno": node.lineno,
                    "end_lineno": node.end_lineno,
                    "bases": [
                        ast.unparse(base)
                        for base in node.bases
                    ],
                })

            # 提取普通函数和异步函数
            elif isinstance(
                node,
                (ast.FunctionDef, ast.AsyncFunctionDef),
            ):

                symbols.append({
                    "type": "function",
                    "name": node.name,
                    "lineno": node.lineno,
                    "end_lineno": node.end_lineno,
                    "arguments": get_function_arguments(node),
                    "is_async": isinstance(
                        node,
                        ast.AsyncFunctionDef,
                    ),
                })

            # 提取 import 模块
            elif isinstance(node, ast.Import):

                for alias in node.names:
                    imports.add(alias.name)

            # 提取 from ... import ...
            elif isinstance(node, ast.ImportFrom):

                module_name = (
                    "." * node.level + (node.module or "")
                )

                imports.add(module_name)

        # 按照代码出现的位置排序
        symbols.sort(
            key=lambda item: item["lineno"]
        )

        return {
            "symbols": symbols,
            "imports": sorted(imports),
            "parse_error": None,
            "parse_error_type": None,
        }

    except SyntaxError as exc:

        return {
            "symbols": [],
            "imports": [],
            "parse_error": (
                f"Syntax error at line {exc.lineno}: {exc.msg}"
            ),
            "parse_error_type": "SyntaxError",
        }

    except RecursionError as exc:

        return {
            "symbols": [],
            "imports": [],
            "parse_error": (
                f"Recursion error: {str(exc) or 'maximum recursion depth exceeded'}"
            ),
            "parse_error_type": "RecursionError",
        }
