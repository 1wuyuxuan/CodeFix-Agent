import ast
import builtins
import sys

import pytest

import app.services.dependency_analyzer as dependency_analyzer_module

from app.services.dependency_analyzer import (
    analyze_repository_dependencies,
    module_file,
    resolve_import_base,
)

def write_file(root, relative_path, content):
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_module_file_supports_pyi(tmp_path):
    write_file(tmp_path, "pkg/__init__.pyi", "")
    write_file(tmp_path, "pkg/helper.pyi", "def run(): ...\n")
    assert module_file(tmp_path, "pkg") == "pkg/__init__.pyi"
    assert module_file(tmp_path, "pkg.helper") == "pkg/helper.pyi"


def test_relative_import_from_pyi_package():
    node = ast.parse("from . import helper").body[0]
    result = resolve_import_base(node, "pkg/__init__.pyi")
    assert result == "pkg"


def test_local_direct_import(tmp_path):
    write_file(tmp_path, "pkg/__init__.py", "")
    write_file(tmp_path, "pkg/helper.py", "def run():\n    return True\n")
    write_file(tmp_path, "main.py", """
def main():
    from pkg.helper import run as do_run
    do_run()
""")
    result = analyze_repository_dependencies(tmp_path)
    call = next(item for item in result["call_sites"] if item["call_name"] == "do_run")
    assert call["resolution_method"] == "direct_import"
    assert call["candidate_targets"][0]["file"] == "pkg/helper.py"


def test_local_module_import(tmp_path):
    write_file(tmp_path, "pkg/__init__.py", "")
    write_file(tmp_path, "pkg/helper.py", "def run():\n    return True\n")
    write_file(tmp_path, "main.py", """
def main():
    import pkg.helper as helper
    helper.run()
""")
    result = analyze_repository_dependencies(tmp_path)
    call = next(item for item in result["call_sites"] if item["call_name"] == "helper.run")
    assert call["resolution_method"] == "imported_module"
    assert call["candidate_targets"][0]["file"] == "pkg/helper.py"


def test_nested_function_inherits_outer_import(tmp_path):
    write_file(tmp_path, "pkg/__init__.py", "")
    write_file(tmp_path, "pkg/helper.py", "def run():\n    return True\n")
    write_file(tmp_path, "main.py", """
def outer():
    import pkg.helper as helper
    def inner():
        helper.run()
    inner()
""")
    result = analyze_repository_dependencies(tmp_path)
    call = next(item for item in result["call_sites"] if item["call_name"] == "helper.run")
    assert call["resolution_method"] == "imported_module"
    assert call["candidate_targets"][0]["file"] == "pkg/helper.py"


def test_local_import_overrides_module_import(tmp_path):
    write_file(tmp_path, "pkg/__init__.py", "")
    write_file(tmp_path, "pkg/one.py", "def run():\n    return 1\n")
    write_file(tmp_path, "pkg/two.py", "def run():\n    return 2\n")
    write_file(tmp_path, "main.py", """
import pkg.one as helper
def main():
    import pkg.two as helper
    helper.run()
""")
    result = analyze_repository_dependencies(tmp_path)
    call = next(item for item in result["call_sites"] if item["call_name"] == "helper.run")
    assert call["candidate_targets"][0]["file"] == "pkg/two.py"


def test_local_import_rebinding_is_resolved_per_call_site(tmp_path):
    write_file(tmp_path, "pkg/__init__.py", "")
    write_file(
        tmp_path,
        "pkg/one.py",
        "def run():\n    return 1\n",
    )
    write_file(
        tmp_path,
        "pkg/two.py",
        "def run():\n    return 2\n",
    )
    write_file(
        tmp_path,
        "main.py",
        """
def main():
    import pkg.one as helper
    helper.run()

    import pkg.two as helper
    helper.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = [
        item
        for item in result["call_sites"]
        if item["call_name"] == "helper.run"
    ]

    assert len(calls) == 2

    assert calls[0]["candidate_targets"][0]["file"] == (
        "pkg/one.py"
    )

    assert calls[1]["candidate_targets"][0]["file"] == (
        "pkg/two.py"
    )


def test_module_level_import_rebinding_is_resolved_per_call_site(
    tmp_path,
):
    write_file(tmp_path, "pkg/__init__.py", "")

    write_file(
        tmp_path,
        "pkg/one.py",
        "def run():\n    return 1\n",
    )

    write_file(
        tmp_path,
        "pkg/two.py",
        "def run():\n    return 2\n",
    )

    write_file(
        tmp_path,
        "main.py",
        """
import pkg.one as helper
helper.run()

import pkg.two as helper
helper.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = [
        item
        for item in result["call_sites"]
        if item["call_name"] == "helper.run"
    ]

    assert len(calls) == 2

    assert calls[0]["candidate_targets"][0]["file"] == (
        "pkg/one.py"
    )

    assert calls[1]["candidate_targets"][0]["file"] == (
        "pkg/two.py"
    )


def test_same_name_nested_functions_resolve_by_scope(tmp_path):
    write_file(tmp_path, "main.py", """
def outer():
    def helper():
        return 1
    def inner():
        helper()
    inner()
def other():
    def helper():
        return 2
""")
    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "helper" and item["caller_name"] == "inner"
    )
    assert call["resolution_method"] == "same_scope"
    assert len(call["candidate_targets"]) == 1
    assert call["candidate_targets"][0]["qualified_name"] == "outer.helper"


def test_instance_method_from_constructor_is_resolved(tmp_path):
    write_file(tmp_path, "pkg/worker.py", """
class Worker:
    def run(self):
        return True
""")
    write_file(tmp_path, "main.py", """
from pkg.worker import Worker
def main():
    worker = Worker()
    worker.run()
""")
    result = analyze_repository_dependencies(tmp_path)
    call = next(item for item in result["call_sites"] if item["call_name"] == "worker.run")
    assert call["resolution_method"] == "instance_method"
    assert call["candidate_targets"][0]["qualified_name"] == "Worker.run"


def test_annotated_parameter_instance_method_is_resolved(tmp_path):
    write_file(tmp_path, "pkg/worker.py", """
class Worker:
    def run(self):
        return True
""")
    write_file(tmp_path, "main.py", """
from pkg.worker import Worker
def main(worker: Worker):
    worker.run()
""")
    result = analyze_repository_dependencies(tmp_path)
    call = next(item for item in result["call_sites"] if item["call_name"] == "worker.run")
    assert call["resolution_method"] == "instance_method"
    assert call["candidate_targets"][0]["file"] == "pkg/worker.py"


def test_external_instance_method_is_classified(tmp_path):
    write_file(tmp_path, "main.py", """
from external_lib import Client
def main():
    client = Client()
    client.execute()
""")
    result = analyze_repository_dependencies(tmp_path)
    call = next(item for item in result["call_sites"] if item["call_name"] == "client.execute")
    assert call["resolution_method"] == "external_instance_method"


def test_builtin_calls_are_classified(tmp_path):
    write_file(tmp_path, "main.py", """
def main(value):
    text = str(value)
    size = len(value)
    data = {}
    data.get("key")
    values = []
    values.append(1)
""")
    result = analyze_repository_dependencies(tmp_path)
    methods = {
        item["call_name"]: item["resolution_method"]
        for item in result["call_sites"]
    }
    assert methods["str"] == "builtin"
    assert methods["len"] == "builtin"
    assert methods["data.get"] == "builtin_method"
    assert methods["values.append"] == "builtin_method"


def test_external_imported_object_method_is_classified(tmp_path):
    write_file(tmp_path, "main.py", """
from alembic import context
def main():
    context.configure()
""")
    result = analyze_repository_dependencies(tmp_path)
    call = next(item for item in result["call_sites"] if item["call_name"] == "context.configure")
    assert call["resolution_method"] == "external_import_method"


def test_unresolved_summary_excludes_external_and_builtin_calls(tmp_path):
    write_file(tmp_path, "main.py", """
from external_lib import Client
def main():
    client = Client()
    client.execute()
    print("hello")
    missing_function()
""")
    result = analyze_repository_dependencies(tmp_path)
    methods = [item["resolution_method"] for item in result["call_sites"]]
    assert result["summary"]["external_call_count"] == 2
    assert result["summary"]["builtin_call_count"] == 1
    assert result["summary"]["unresolved_call_count"] == 1
    assert methods.count("unresolved") == 1


def test_loop_variable_types_are_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
def analyze(text: str, records: list[dict]):
    for line in text.splitlines():
        line.startswith("+")

    for record in records:
        record.get("name")
""",
    )
    result = analyze_repository_dependencies(tmp_path)
    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }
    assert calls["line.startswith"]["resolution_method"] == "builtin_method"
    assert calls["record.get"]["resolution_method"] == "builtin_method"


def test_path_type_is_preserved_after_join(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(root: Path):
    file_path = root / "main.py"
    file_path.resolve()
""",
    )
    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "file_path.resolve"
    )
    assert call["resolution_method"] == "external_instance_method"


def test_regex_match_return_type_is_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import re

PATTERN = re.compile("test")

def analyze(text: str):
    match = PATTERN.search(text)
    match.group(0)
""",
    )
    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "match.group"
    )
    assert call["resolution_method"] == "external_instance_method"


def test_session_factory_type_is_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from sqlalchemy.orm import sessionmaker

SessionLocal = sessionmaker()

def get_db():
    db = SessionLocal()
    db.close()
""",
    )
    result = analyze_repository_dependencies(tmp_path)
    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }
    assert calls["SessionLocal"]["resolution_method"] == "external_factory"
    assert calls["db.close"]["resolution_method"] == "external_instance_method"



def test_function_return_annotation_is_used_for_variable_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def resolve_file(root: Path) -> Path | None:
    return root

def analyze(root: Path):
    file_path = resolve_file(root)
    file_path.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "file_path.exists"
    )

    assert call["caller_variable_types"]["file_path"] == "Path"
    assert call["resolution_method"] == "external_instance_method"


def test_unannotated_function_return_type_is_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def resolve_file(root: Path):
    return root

def analyze(root: Path):
    file_path = resolve_file(root)
    file_path.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "file_path.exists"
    )

    assert call["caller_variable_types"]["file_path"] == "Path"
    assert call["resolution_method"] == "external_instance_method"


def test_imported_function_return_type_is_inferred(tmp_path):
    write_file(tmp_path, "pkg/__init__.py", "")
    write_file(
        tmp_path,
        "pkg/path_utils.py",
        """
from pathlib import Path

def resolve_file(root: Path) -> Path:
    return root
""",
    )
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path
from pkg.path_utils import resolve_file as locate

def analyze(root: Path):
    file_path = locate(root)
    file_path.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "file_path.exists"
    )

    assert call["caller_variable_types"]["file_path"] == "Path"
    assert call["resolution_method"] == "external_instance_method"


def test_imported_function_alias_preserves_nested_dict_return_structure(tmp_path):
    write_file(
        tmp_path,
        "pkg/__init__.py",
        "",
    )

    write_file(
        tmp_path,
        "pkg/result_builder.py",
        """
def build_result():
    return {
        "call_sites": [
            {"call_name": "foo"}
        ]
    }
""",
    )

    write_file(
        tmp_path,
        "main.py",
        """
from pkg.result_builder import build_result as create_result

def analyze():
    result = create_result()

    for call in result["call_sites"]:
        call.get("call_name")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "call.get"
    )

    variable_types = call["caller_variable_types"]

    # 验证函数返回字典结构
    assert variable_types["result"] == "dict"
    assert variable_types["result{}"] == "list"
    assert variable_types["result{}[]"] == "dict"

    # 验证循环变量类型
    assert variable_types["call"] == "dict"

    # 验证方法调用分类
    assert call["resolution_method"] == "builtin_method"


def test_module_alias_preserves_nested_dict_return_structure(tmp_path):
    write_file(
        tmp_path,
        "pkg/__init__.py",
        "",
    )

    write_file(
        tmp_path,
        "pkg/result_builder.py",
        """
def build_result():
    return {
        "call_sites": [
            {"call_name": "foo"}
        ]
    }
""",
    )

    write_file(
        tmp_path,
        "main.py",
        """
import pkg.result_builder as builder

def analyze():
    result = builder.build_result()

    for call in result["call_sites"]:
        call.get("call_name")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "call.get"
    )

    variable_types = call["caller_variable_types"]

    assert variable_types["result"] == "dict"
    assert variable_types["result{}"] == "list"
    assert variable_types["result{}[]"] == "dict"
    assert variable_types["call"] == "dict"

    assert call["resolution_method"] == "builtin_method"


def test_function_return_container_item_type_is_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
def load_records() -> list[dict]:
    return []

def analyze():
    for record in load_records():
        record.get("name")
""",
    )

    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "record.get"
    )

    assert call["caller_variable_types"]["record"] == "dict"
    assert call["resolution_method"] == "builtin_method"


def test_instance_attribute_container_types_are_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
class Collector:
    def __init__(self):
        self.items = []
        self.mapping = {}
        self.names = set()

    def add(self, key):
        self.items.append(key)
        self.mapping.pop(key, None)
        self.names.add(key)
""",
    )

    result = analyze_repository_dependencies(tmp_path)
    methods = {
        item["call_name"]: item["resolution_method"]
        for item in result["call_sites"]
    }

    assert methods["self.items.append"] == "builtin_method"
    assert methods["self.mapping.pop"] == "builtin_method"
    assert methods["self.names.add"] == "builtin_method"


def test_external_inherited_method_is_classified(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import ast

class Visitor(ast.NodeVisitor):
    def visit_name(self, node):
        self.visit(node)
""",
    )

    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "self.visit"
    )

    assert call["resolution_method"] == "external_instance_method"


def test_project_inherited_method_is_resolved(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
class Base:
    def run(self):
        return True

class Child(Base):
    def call(self):
        self.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "self.run"
    )

    assert call["resolution_method"] == "inherited_method"
    assert call["candidate_targets"][0]["qualified_name"] == "Base.run"


def test_model_field_types_are_inferred_for_loop_items(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pydantic import BaseModel

class Finding(BaseModel):
    file: str

class Diagnosis(BaseModel):
    findings: list[Finding]

def validate(diagnosis: Diagnosis):
    for finding in diagnosis.findings:
        finding.file.replace("/", "\\\\")
        finding.model_copy()
""",
    )

    result = analyze_repository_dependencies(tmp_path)
    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert calls["finding.file.replace"]["resolution_method"] == "builtin_method"
    assert calls["finding.model_copy"]["resolution_method"] == "external_instance_method"


def test_unknown_function_name_is_not_used_as_return_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
def helper():
    pass

def analyze():
    value = helper()
    value.missing_method()
""",
    )

    result = analyze_repository_dependencies(tmp_path)
    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.missing_method"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_nested_function_inside_method_resolves_self_method(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
class Worker:
    def run(self):
        return True

    def process(self):
        def helper():
            self.run()
        helper()
"""
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "self.run"
    )

    assert call["caller_name"] == "helper"
    assert call["caller_class"] is None

    assert call["caller_qualified_name"] == "Worker.process.helper"

    assert call["caller_variable_types"]["self"] == "Worker"

    assert call["resolution_method"] == "instance_method"

    assert (
        call["candidate_targets"][0]["qualified_name"]
        == "Worker.run"
    )

def test_instance_method_from_project_parent_is_resolved(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
class Base:
    def run(self):
        return True


class Worker(Base):
    pass


def main():
    worker = Worker()
    worker.run()
"""
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "worker.run"
    )

    assert call["resolution_method"] == "inherited_method"

    assert (
        call["candidate_targets"][0]["qualified_name"]
        == "Base.run"
    )

def test_builtin_methods_on_complex_receivers_are_classified(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
def analyze(text: str):
    text[:1].isupper()
    "\\n".join([text])
""",
    )

    result = analyze_repository_dependencies(
        tmp_path
    )

    methods = {
        item["target_name"]: item["resolution_method"]
        for item in result["call_sites"]
    }

    assert methods["isupper"] == "builtin_method"
    assert methods["join"] == "builtin_method"

def test_typed_dict_get_and_nested_iterable_types_are_inferred(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from typing import TypedDict

class Definition(TypedDict):
    file: str

class Dependency(TypedDict):
    targets: list[Definition]

class SymbolContext(TypedDict):
    definition: Definition
    upstream_callers: list[Definition]
    downstream_dependencies: list[Dependency]

class FileInfo(TypedDict):
    symbols: list[SymbolContext]

def analyze(files: list[FileInfo]):
    for file_info in files:
        for symbol_context in file_info.get("symbols", []):
            definition = symbol_context.get("definition")
            definition.get("file")

            for item in symbol_context.get(
                "upstream_callers", []
            ):
                item.get("file")

            for dependency in symbol_context.get(
                "downstream_dependencies", []
            ):
                for target in dependency.get("targets", []):
                    target.get("file")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = result["call_sites"]

    expected_calls = {
        "file_info.get",
        "symbol_context.get",
        "definition.get",
        "item.get",
        "dependency.get",
        "target.get",
    }

    for call_name in expected_calls:
        call = next(
            item
            for item in calls
            if item["call_name"] == call_name
        )

        assert call["resolution_method"] == "builtin_method"

def test_dict_get_infers_default_value_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
def analyze(context: dict):
    symbol = context.get("symbol", {})
    symbol.get("name")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert (
        calls["context.get"]["resolution_method"]
        == "builtin_method"
    )

    assert (
        calls["symbol.get"]["resolution_method"]
        == "builtin_method"
    )

def test_private_class_constructor_and_annotated_instance_fields_are_inferred(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
class _Worker:
    def __init__(self):
        self.items: list[str] = []

    def run(self):
        self.items.append("test")


def analyze():
    worker = _Worker()
    worker.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert (
        calls["worker.run"]["resolution_method"]
        == "instance_method"
    )

    assert (
        calls["self.items.append"]["resolution_method"]
        == "builtin_method"
    )


def test_defaultdict_factory_value_type_is_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from collections import defaultdict

def analyze():
    data = defaultdict(set)
    active = data["active"]
    active.add("alice")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "active.add"
    )

    assert call["caller_variable_types"].get("active") == "set"
    assert call["resolution_method"] == "builtin_method"


def test_nested_defaultdict_factory_value_type_is_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from collections import defaultdict

def analyze():
    data = defaultdict(lambda: defaultdict(set))

    users = data["users"]
    active = users["active"]

    active.add("alice")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "active.add"
    )

    assert call["caller_variable_types"].get("active") == "set"
    assert call["resolution_method"] == "builtin_method"


def test_bool_or_expression_infers_string_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import os

def analyze(value: str):
    result = (
        value or os.getenv("CODEFIX_KEY", "")
    ).strip()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["target_name"] == "strip"
    )

    assert call["receiver_type"] == "str"
    assert call["resolution_method"] == "builtin_method"


def test_list_comprehension_variable_type_is_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
def analyze(evidence: str):
    lines = [
        item
        for item in evidence.splitlines()
        if item.strip()
    ]
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "item.strip"
    )

    assert call["receiver_type"] == "str"
    assert call["resolution_method"] == "builtin_method"

def test_comprehension_result_item_types_are_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(paths: list[Path]):
    list_items = [path for path in paths]
    set_items = {path for path in paths}
    generator_items = (path for path in paths)

    list_items[0].read_text()

    for path in set_items:
        path.read_text()

    for path in generator_items:
        path.read_text()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = [
        item for item in result["call_sites"]
        if item["target_name"] == "read_text"
    ]

    assert len(calls) == 3

    assert all(
        item["receiver_type"] == "Path"
        for item in calls
    )

    assert all(
        item["resolution_method"] == "external_instance_method"
        for item in calls
    )

def test_sqlalchemy_scalar_result_methods_are_classified(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from sqlalchemy.orm import Session

def analyze(session: Session, statement):
    result = session.scalars(statement)

    rows = result.all()
    rows.append("item")

    result.first()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert calls["result.all"]["receiver_type"] == "ScalarResult"

    assert calls["result.first"]["receiver_type"] == "ScalarResult"

    assert calls["rows.append"]["receiver_type"] == "list"

    assert calls["rows.append"]["resolution_method"] == (
        "builtin_method"
    )

def test_if_expression_with_different_types_is_unknown(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    mixed = Path("test.txt") if flag else "hello"

    same = (
        Path("one.txt")
        if flag
        else Path("two.txt")
    )

    mixed.read_text()
    same.read_text()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
        if item["target_name"] == "read_text"
    }

    assert calls["mixed.read_text"]["receiver_type"] is None

    assert calls["mixed.read_text"]["resolution_method"] == (
        "unresolved_attribute_call"
    )

    assert calls["same.read_text"]["receiver_type"] == "Path"

    assert calls["same.read_text"]["resolution_method"] == (
        "external_instance_method"
    )

def test_list_concatenation_item_type_is_inferred(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
def analyze(text: str, code_blocks: list[str]):
    candidates = code_blocks + [text]

    for candidate in candidates:
        candidate.strip()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "candidate.strip"
    )

    print("\n接收对象类型:", call.get("receiver_type"))
    print("接收对象名称:", call.get("receiver_name"))
    print("接收对象路径:", call.get("receiver_path"))
    print(
        "调用位置变量类型:",
        call.get("caller_variable_types")
    )

    assert call["receiver_type"] == "str"
    assert call["resolution_method"] == "builtin_method"


def test_reassignment_to_unknown_expression_clears_previous_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("file.txt")
    value = unknown_factory()
    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_rhs_calls_use_previous_variable_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("file.txt")
    value = unknown_factory(value.exists())
""",
    )

    result = analyze_repository_dependencies(
        tmp_path
    )

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["receiver_type"] == "Path"
    assert (
        call["resolution_method"]
        == "external_instance_method"
    )


def test_if_branches_with_different_types_clear_inferred_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    if flag:
        value = "hello"
    else:
        value = Path("test.txt")

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_if_branches_with_same_type_preserve_inferred_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    if flag:
        value = Path("one.txt")
    else:
        value = Path("two.txt")

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"
    assert call["resolution_method"] == "external_instance_method"


def test_if_without_else_clears_type_after_unknown_reassignment(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    if flag:
        value = unknown_factory()

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_for_loop_unknown_reassignment_clears_previous_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(paths: list[str]):
    value = Path("test.txt")

    for path in paths:
        value = unknown_factory()

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_for_loop_same_type_reassignment_preserves_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(paths: list[str]):
    value = Path("test.txt")

    for path in paths:
        value = Path(path)

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"
    assert call["resolution_method"] == "external_instance_method"


def test_for_loop_new_variable_does_not_leak_after_loop(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(paths: list[str]):
    for path in paths:
        value = Path(path)

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"

def test_named_expression_unknown_assignment_clears_previous_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("test.txt")
    (value := unknown_factory())
    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]

    assert (
        call["resolution_method"]
        == "unresolved_attribute_call"
    )

def test_named_expression_updates_to_new_known_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("test.txt")
    (value := "hello")
    value.strip()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.strip"
    )

    assert call["receiver_type"] == "str"
    assert call["resolution_method"] == "builtin_method"


def test_while_loop_different_types_clear_inferred_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    while flag:
        value = "hello"

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_while_loop_same_type_preserves_inferred_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    while flag:
        value = Path("other.txt")

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"
    assert call["resolution_method"] == "external_instance_method"


def test_while_loop_new_variable_does_not_leak_after_loop(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    while flag:
        value = Path("test.txt")

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_while_loop_unknown_reassignment_clears_previous_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    while flag:
        value = unknown_factory()

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_call_receiver_type_uses_pre_argument_state(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = unknown_factory()
    value.resolve((value := Path("test.txt")))
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.resolve"
    )

    assert call["receiver_type"] is None

    assert (
        call["resolution_method"]
        == "unresolved_attribute_call"
    )

def test_for_else_with_break_clears_uncertain_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(items):
    value = Path("test.txt")

    for item in items:
        break
    else:
        value = "text"

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"

def test_while_else_with_break_clears_uncertain_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    while flag:
        break
    else:
        value = "text"

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_while_continue_clears_uncertain_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    while flag:
        value = "text"
        continue
        value = Path("other.txt")

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_for_loop_continue_clears_uncertain_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(items):
    value = Path("test.txt")

    for item in items:
        value = "text"
        continue
        value = Path("other.txt")

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"


def test_while_continue_inside_if_clears_uncertain_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag, condition):
    value = Path("test.txt")

    while flag:
        if condition:
            value = "text"
            continue

        value = Path("other.txt")

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]
    assert call["resolution_method"] == "unresolved_attribute_call"

def test_return_branch_terminates_if_path(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    if flag:
        return
    else:
        value = "text"

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["receiver_type"] == "str"
    assert call["resolution_method"] == "unresolved_attribute_call"

def test_raise_branch_terminates_if_path(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    if flag:
        raise RuntimeError("stop")
    else:
        value = "text"

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["receiver_type"] == "str"
    assert call["resolution_method"] == "unresolved_attribute_call"

def test_unreachable_assignment_after_return_does_not_override_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("test.txt")

    return

    value = "text"
    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"
    assert call["receiver_type"] == "Path"

def test_unreachable_assignment_after_raise_does_not_override_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("test.txt")

    raise RuntimeError("stop")

    value = "text"
    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"
    assert call["receiver_type"] == "Path"

def test_return_inside_while_preserves_zero_iteration_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    while flag:
        return

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["receiver_type"] == "Path"

def test_raise_inside_while_preserves_zero_iteration_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    while flag:
        raise RuntimeError("stop")

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["receiver_type"] == "Path"


def test_for_else_return_terminates_normal_path(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(items):
    value = Path("test.txt")

    for item in items:
        pass
    else:
        return

    value = "hello"
    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"
    assert call["receiver_type"] == "Path"


def test_while_else_raise_terminates_normal_path(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    while flag:
        pass
    else:
        raise RuntimeError("stop")

    value = "hello"
    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"
    assert call["receiver_type"] == "Path"


def test_for_else_return_preserves_break_path(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(items):
    value = Path("test.txt")

    for item in items:
        value = "hello"
        break
    else:
        return

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "str"
    assert call["receiver_type"] == "str"


def test_unreachable_assignment_after_return_inside_try_does_not_override_type(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("test.txt")

    try:
        return
        value = "hello"
    finally:
        pass

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"
    assert call["receiver_type"] == "Path"


def test_try_finally_preserves_normal_path_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze(flag):
    value = Path("test.txt")

    try:
        if flag:
            value = "hello"
            return
    finally:
        value = value

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"

def test_finally_return_overrides_try_return(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("test.txt")

    try:
        value = "hello"
        return
    finally:
        value = Path("finally.txt")
        return

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"

def test_finally_raise_overrides_try_return(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("test.txt")

    try:
        value = "hello"
        return
    finally:
        value = "finally"
        raise RuntimeError("stop")

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "str"

def test_try_except_merges_different_variable_types(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    try:
        value = Path("test.txt")
    except Exception:
        value = "hello"

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert "value" not in call["caller_variable_types"]

    assert (
        call["resolution_method"]
        == "unresolved_attribute_call"
    )


def test_try_except_does_not_catch_unmatched_exception(
    tmp_path,
):
    write_file(
        tmp_path,
        "main.py",
        """
from pathlib import Path

def analyze():
    value = Path("test.txt")

    try:
        raise TypeError("error")
    except ValueError:
        value = "hello"

    value.exists()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "value.exists"
    )

    assert call["caller_variable_types"]["value"] == "Path"
    assert call["receiver_type"] == "Path"

def test_conditional_imports_do_not_use_last_branch_alias(
    tmp_path,
):
    write_file(tmp_path, "pkg/__init__.py", "")

    write_file(
        tmp_path,
        "pkg/one.py",
        "def run():\n    return 1\n",
    )

    write_file(
        tmp_path,
        "pkg/two.py",
        "def run():\n    return 2\n",
    )

    write_file(
        tmp_path,
        "main.py",
        """
def main(flag):
    if flag:
        import pkg.one as helper
    else:
        import pkg.two as helper

    helper.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "helper.run"
    )

    # 不能因为最后遍历了 pkg.two，
    # 就错误地将调用唯一解析到 pkg.two。

    print("Resolution:", call["resolution_method"])

    print(
        "Candidates:",
        [
            item["file"]
            for item in call["candidate_targets"]
        ],
    )
    assert not (
        len(call["candidate_targets"]) == 1
        and call["candidate_targets"][0]["file"]
        in {"pkg/one.py", "pkg/two.py"}
    )

def test_conditional_imports_collect_all_possible_targets(
    tmp_path,
):
    write_file(tmp_path, "pkg/__init__.py", "")

    write_file(
        tmp_path,
        "pkg/one.py",
        "def run():\n    return 1\n",
    )

    write_file(
        tmp_path,
        "pkg/two.py",
        "def run():\n    return 2\n",
    )

    write_file(
        tmp_path,
        "main.py",
        """
def main(flag):
    if flag:
        import pkg.one as helper
    else:
        import pkg.two as helper

    helper.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "helper.run"
    )

    candidate_files = {
        item["file"]
        for item in call["candidate_targets"]
    }

    assert candidate_files == {
        "pkg/one.py",
        "pkg/two.py",
    }

    assert call["resolution_method"] == (
        "conditional_imported_module"
    )


def test_nested_function_local_conditional_import_does_not_keep_outer_alias(
    tmp_path,
):
    write_file(tmp_path, "pkg/__init__.py", "")

    write_file(
        tmp_path,
        "pkg/one.py",
        "def run():\n    return 1\n",
    )

    write_file(
        tmp_path,
        "pkg/two.py",
        "def run():\n    return 2\n",
    )

    write_file(
        tmp_path,
        "main.py",
        """
def outer():
    import pkg.one as helper

    def inner(flag):
        if flag:
            import pkg.two as helper

        helper.run()

    inner(True)
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "helper.run"
    )

    assert call["caller_qualified_name"] == "outer.inner"

    assert {
        item["file"]
        for item in call["candidate_targets"]
    } == {"pkg/two.py"}

def test_multi_level_inherited_method_is_resolved(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
class A:
    def run(self):
        return True

class B(A):
    pass

class C(B):
    def call(self):
        self.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "self.run"
    )

    assert call["resolution_method"] == "inherited_method"
    assert call["candidate_targets"][0]["qualified_name"] == "A.run"

def test_multiple_inheritance_resolves_method(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
class A:
    def run(self):
        return "A"

class B:
    def execute(self):
        return "B"

class C(A, B):
    def call(self):
        self.execute()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "self.execute"
    )

    assert call["resolution_method"] == "inherited_method"
    assert call["candidate_targets"][0]["qualified_name"] == "B.execute"

def test_multiple_inheritance_respects_mro(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
class A:
    def run(self):
        return "A"

class B:
    def run(self):
        return "B"

class C(A, B):
    def call(self):
        self.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "self.run"
    )

    assert call["resolution_method"] == "inherited_method"
    assert len(call["candidate_targets"]) == 1
    assert call["candidate_targets"][0]["qualified_name"] == "A.run"


def test_diamond_inheritance_resolves_method(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
class A:
    def run(self):
        return "A"

class B(A):
    pass

class C(A):
    pass

class D(B, C):
    def call(self):
        self.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "self.run"
    )

    assert call["resolution_method"] == "inherited_method"
    assert len(call["candidate_targets"]) == 1
    assert call["candidate_targets"][0]["qualified_name"] == "A.run"



def test_super_method_call_is_resolved(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
class A:
    def run(self):
        return "A"

class B(A):
    def run(self):
        return super().run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item for item in result["call_sites"]
        if item["call_name"] == "super.run"
    )

    print("\n========== SUPER METHOD DEBUG ==========")
    print("Call:", call["call_name"])
    print("Resolution:", call["resolution_method"])
    print("Candidates:", call["candidate_targets"])

    print("Caller context:", {
        "caller_class": call.get("caller_class"),
        "caller_name": call.get("caller_name"),
        "caller_qualified_name": call.get("caller_qualified_name"),
        "caller_function_scopes": call.get("caller_function_scopes"),
    })

    print("Class definitions:", [
        {
            "name": item.get("name"),
            "qualified_name": item.get("qualified_name"),
            "file": item.get("file"),
            "base_names": item.get("base_names"),
        }
        for item in result["definitions"]
        if item.get("kind") == "class"
    ])

    assert call["resolution_method"] == "inherited_method"

    assert (
        call["candidate_targets"][0]["qualified_name"]
        == "A.run"
    )


def test_subprocess_run_text_output_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import subprocess

def analyze(command):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
    )
    result.stdout.replace("\\n", "")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert calls["result.stdout.replace"]["resolution_method"] == (
        "builtin_method"
    )


def test_subprocess_run_bytes_output_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import subprocess

def analyze(command):
    result = subprocess.run(
        command,
        capture_output=True,
    )
    result.stdout.decode("utf-8")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert calls["result.stdout.decode"]["resolution_method"] == (
        "builtin_method"
    )


def test_subprocess_run_dynamic_text_mode_is_unknown(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import subprocess

def analyze(command, use_text_mode):
    result = subprocess.run(
        command,
        capture_output=True,
        text=use_text_mode,
    )
    result.stdout.replace("\\n", "")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "result.stdout.replace"
    )

    assert call["resolution_method"] == "unresolved_attribute_call"


def test_subprocess_run_universal_newlines_output_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import subprocess

def analyze(command):
    result = subprocess.run(
        command,
        capture_output=True,
        universal_newlines=True,
    )
    result.stdout.replace("\\n", "")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert calls["result.stdout.replace"]["resolution_method"] == (
        "builtin_method"
    )


def test_subprocess_run_encoding_none_output_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import subprocess

def analyze(command):
    result = subprocess.run(
        command,
        capture_output=True,
        encoding=None,
    )
    result.stdout.decode("utf-8")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert calls["result.stdout.decode"]["resolution_method"] == (
        "builtin_method"
    )


def test_subprocess_run_errors_output_type(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import subprocess

def analyze(command):
    result = subprocess.run(
        command,
        capture_output=True,
        errors="replace",
    )
    result.stdout.replace("\\n", "")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert calls["result.stdout.replace"]["resolution_method"] == (
        "builtin_method"
    )

def test_subprocess_run_kwargs_mode_is_unknown(tmp_path):
    write_file(
        tmp_path,
        "main.py",
        """
import subprocess

def analyze(command, options):
    result = subprocess.run(
        command,
        capture_output=True,
        **options,
    )
    result.stdout.replace("\\n", "")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "result.stdout.replace"
    )

    assert call["resolution_method"] == "unresolved_attribute_call"

def test_pytest_tmp_path_fixture_type(tmp_path):
    write_file(
        tmp_path,
        "test_example.py",
        """
def test_example(tmp_path):
    file = tmp_path / "example.py"
    file.write_text("hello")
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "file.write_text"
    )

    assert call["receiver_type"] == "Path"

    assert call["resolution_method"] == (
        "external_instance_method"
    )


def test_pytest_monkeypatch_fixture_type(tmp_path):
    write_file(
        tmp_path,
        "test_example.py",
        """
def test_example(monkeypatch):
    monkeypatch.setattr("module.VALUE", 123)
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "monkeypatch.setattr"
    )

    assert call["receiver_type"] == "MonkeyPatch"

def test_sqlalchemy_db_session_fixture_type(tmp_path):
    write_file(
        tmp_path,
        "test_example.py",
        """
def test_example(db_session):
    db_session.commit()
    db_session.refresh(object())
    db_session.add(object())
    db_session.expire_all()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    expected_methods = [
        "db_session.commit",
        "db_session.refresh",
        "db_session.add",
        "db_session.expire_all",
    ]

    for method in expected_methods:
        assert calls[method]["receiver_type"] == "Session"
        assert calls[method]["resolution_method"] == (
            "external_instance_method"
        )


def test_sqlalchemy_session_scalars_return_type(tmp_path):
    write_file(
        tmp_path,
        "test_example.py",
        """
def test_example(db_session):
    result = db_session.scalars(object())
    result.all()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    calls = {
        item["call_name"]: item
        for item in result["call_sites"]
    }

    assert calls["db_session.scalars"]["receiver_type"] == "Session"

    assert calls["result.all"]["receiver_type"] == "ScalarResult"


@pytest.mark.parametrize(
    "method_name",
    [
        "setattr",
        "delattr",
        "setitem",
        "delitem",
        "syspath_prepend",
        "chdir",
        "undo",
    ],
)
def test_pytest_monkeypatch_methods_are_recognized(
    tmp_path,
    method_name,
):
    write_file(
        tmp_path,
        "test_example.py",
        f"""
import pytest

def test_example(monkeypatch):
    monkeypatch.{method_name}(object(), "value", 1)
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == f"monkeypatch.{method_name}"
    )

    assert call["resolution_method"] == "external_instance_method"


def test_module_level_conditional_imports_are_merged_for_functions(
    tmp_path,
):
    write_file(tmp_path, "pkg/__init__.py", "")

    write_file(
        tmp_path,
        "pkg/one.py",
        "def run():\n    return 1\n",
    )

    write_file(
        tmp_path,
        "pkg/two.py",
        "def run():\n    return 2\n",
    )

    write_file(
        tmp_path,
        "main.py",
        """
if flag:
    import pkg.one as helper
else:
    import pkg.two as helper

def main():
    helper.run()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "helper.run"
    )

    candidate_files = {
        item["file"]
        for item in call["candidate_targets"]
    }

    assert candidate_files == {
        "pkg/one.py",
        "pkg/two.py",
    }

    assert call["resolution_method"] == (
        "conditional_imported_module"
    )


def test_outer_conditional_imports_are_inherited_by_nested_function(
    tmp_path,
):
    write_file(tmp_path, "pkg/__init__.py", "")

    write_file(
        tmp_path,
        "pkg/one.py",
        "def run():\n    return 1\n",
    )

    write_file(
        tmp_path,
        "pkg/two.py",
        "def run():\n    return 2\n",
    )

    write_file(
        tmp_path,
        "main.py",
        """
def outer(flag):
    if flag:
        import pkg.one as helper
    else:
        import pkg.two as helper

    def inner():
        helper.run()

    inner()
""",
    )

    result = analyze_repository_dependencies(tmp_path)

    call = next(
        item
        for item in result["call_sites"]
        if item["call_name"] == "helper.run"
    )

    candidate_files = {
        item["file"]
        for item in call["candidate_targets"]
    }

    assert call["caller_qualified_name"] == "outer.inner"

    assert candidate_files == {
        "pkg/one.py",
        "pkg/two.py",
    }

    assert call["resolution_method"] == (
        "conditional_imported_module"
    )


# ============================================================
# Recursion protection regression tests
# ============================================================


def test_get_call_name_handles_deep_ast_without_recursion_error():
    """深层属性链和函数调用不应触发递归异常。"""

    depth = sys.getrecursionlimit() + 100

    # 深层属性链
    node = ast.Name(id="root", ctx=ast.Load())

    for _ in range(depth):
        node = ast.Attribute(
            value=node,
            attr="child",
            ctx=ast.Load(),
        )

    result = dependency_analyzer_module.get_call_name(node)

    assert result is not None
    assert result.startswith("root.child")
    assert result.count(".") == depth

    # 深层函数调用
    node = ast.Name(id="factory", ctx=ast.Load())

    for _ in range(depth):
        node = ast.Call(
            func=node,
            args=[],
            keywords=[],
        )

    assert dependency_analyzer_module.get_call_name(node) == "factory"


def test_annotation_helpers_handle_deep_nested_annotations():
    """注解解析应保留正常推断，并限制极深层递归。"""

    def parse_annotation(source):
        return ast.parse(source, mode="eval").body

    # 正常类型注解
    normal_cases = [
        ("str", "str"),
        ("list[int]", "list"),
        ("dict[str, int]", "dict"),
        ("Optional[str]", "str"),
        ("Optional[list[int]]", "list"),
        ("Union[str, None]", "str"),
        ("int | None", "int"),
    ]

    for source, expected in normal_cases:
        result = dependency_analyzer_module._annotation_type_name(
            parse_annotation(source)
        )
        assert result == expected

    # 正常容器元素类型
    element_cases = [
        ("list[int]", "int"),
        ("dict[str, int]", "str"),
        ("Optional[list[int]]", "int"),
        ("Union[list[str], None]", "str"),
        ("list[Optional[str]]", "str"),
        ("tuple[int, str]", "int"),
    ]

    for source, expected in element_cases:
        result = dependency_analyzer_module._annotation_element_type_name(
            parse_annotation(source)
        )
        assert result == expected

    # 正常范围内的嵌套注解
    node = parse_annotation("list[int]")

    for _ in range(30):
        node = ast.Subscript(
            value=ast.Name(id="Optional", ctx=ast.Load()),
            slice=node,
            ctx=ast.Load(),
        )

    assert dependency_analyzer_module._annotation_type_name(node) == "list"
    assert dependency_analyzer_module._annotation_element_type_name(node) == "int"

    # 超深层注解
    depth = sys.getrecursionlimit() + 100
    node = ast.Name(id="int", ctx=ast.Load())

    for _ in range(depth):
        node = ast.Subscript(
            value=ast.Name(id="Optional", ctx=ast.Load()),
            slice=node,
            ctx=ast.Load(),
        )

    assert dependency_analyzer_module._annotation_type_name(node) is None
    assert dependency_analyzer_module._annotation_element_type_name(node) is None


def test_infer_expression_type_handles_deep_expression():
    """表达式类型推断应安全处理超深层 Await。"""

    depth = sys.getrecursionlimit() + 100

    node = ast.Name(id="value", ctx=ast.Load())

    for _ in range(depth):
        node = ast.Await(value=node)

    result = dependency_analyzer_module._infer_expression_type(
        node,
        {"value": "str"},
        {},
        {},
    )

    assert result is None
    # 深层递归结束后，正常类型推断不应受到影响
    normal_result = dependency_analyzer_module._infer_expression_type(
        ast.Name(id="value", ctx=ast.Load()),
        {"value": "str"},
        {},
        {},
    )

    assert normal_result == "str"


def test_infer_iterable_item_type_handles_deep_calls():
    """可迭代对象类型推断应安全处理超深层函数调用。"""

    depth = sys.getrecursionlimit() + 100

    node = ast.Name(id="items", ctx=ast.Load())

    for _ in range(depth):
        node = ast.Call(
            func=ast.Name(id="sorted", ctx=ast.Load()),
            args=[node],
            keywords=[],
        )

    result = dependency_analyzer_module._infer_iterable_item_type(
        node,
        {"items[]": "int"},
        {},
        {},
        {},
        {},
    )

    assert result is None


def test_infer_dict_value_type_handles_deep_nested_dict():
    """字典 Value 类型推断应保留正常结果并限制递归。"""

    # 普通字典
    simple_dict = ast.Dict(
        keys=[ast.Constant(value="name")],
        values=[ast.Constant(value="hello")],
    )

    result = dependency_analyzer_module._infer_dict_value_type(
        simple_dict,
        {},
        {},
        {},
        depth=1,
    )

    assert result == "str"

    # 嵌套字典
    nested_dict = ast.Dict(
        keys=[ast.Constant(value="outer")],
        values=[
            ast.Dict(
                keys=[ast.Constant(value="inner")],
                values=[ast.Constant(value=123)],
            )
        ],
    )

    result = dependency_analyzer_module._infer_dict_value_type(
        nested_dict,
        {},
        {},
        {},
        depth=2,
    )

    assert result == "int"

    # 超深层嵌套字典
    depth = sys.getrecursionlimit() + 100

    node = ast.Constant(value=1)

    for _ in range(depth):
        node = ast.Dict(
            keys=[ast.Constant(value="key")],
            values=[node],
        )

    result = dependency_analyzer_module._infer_dict_value_type(
        node,
        {},
        {},
        {},
        depth=depth + 1,
    )

    assert result is None


def test_infer_dict_value_item_type_handles_deep_nested_dict():
    """字典 Value 元素类型推断应安全处理深层结构。"""

    # 普通字典中的列表元素
    simple_dict = ast.Dict(
        keys=[ast.Constant(value="items")],
        values=[
            ast.List(
                elts=[
                    ast.Constant(value=1),
                    ast.Constant(value=2),
                ],
                ctx=ast.Load(),
            )
        ],
    )

    result = dependency_analyzer_module._infer_dict_value_item_type(
        simple_dict,
        {},
        {},
        depth=1,
    )

    assert result == "int"

    # 超深层字典
    depth = sys.getrecursionlimit() + 100
    node = ast.Constant(value=1)

    for _ in range(depth):
        node = ast.Dict(
            keys=[ast.Constant(value="key")],
            values=[node],
        )

    result = dependency_analyzer_module._infer_dict_value_item_type(
        node,
        {},
        {},
        depth=depth + 1,
    )

    assert result is None
