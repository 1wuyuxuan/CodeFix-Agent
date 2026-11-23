
import pytest

from app.api.routes.dependency_graph import _find_cycles


def make_edge(source, target):
    return {
        "source": source,
        "target": target,
        "call_count": 1,
    }


def test_find_cycles_without_cycle():
    edges = [
        make_edge("A", "B"),
        make_edge("B", "C"),
        make_edge("A", "C"),
    ]

    assert _find_cycles(edges) == []


def test_find_cycles_with_self_loop():
    edges = [
        make_edge("A", "A"),
    ]

    assert _find_cycles(edges) == [["A", "A"]]


def test_find_cycles_with_two_nodes():
    edges = [
        make_edge("A", "B"),
        make_edge("B", "A"),
    ]

    assert _find_cycles(edges) == [["A", "B", "A"]]


def test_find_cycles_with_three_nodes():
    edges = [
        make_edge("A", "B"),
        make_edge("B", "C"),
        make_edge("C", "A"),
    ]

    assert _find_cycles(edges) == [["A", "B", "C", "A"]]


def test_find_cycles_with_disconnected_components():
    edges = [
        make_edge("A", "B"),
        make_edge("B", "A"),
        make_edge("C", "D"),
        make_edge("D", "C"),
    ]

    cycles = _find_cycles(edges)

    assert len(cycles) == 2
    assert cycles == [
        ["A", "B", "A"],
        ["C", "D", "C"],
    ]


def test_find_cycles_with_empty_edges():
    assert _find_cycles([]) == []


from app.api.routes.dependency_graph import _build_function_call_graph


def make_definition(file, name, lineno):
    return {
        "kind": "function",
        "name": name,
        "qualified_name": name,
        "file": file,
        "lineno": lineno,
        "end_lineno": lineno + 5,
        "parent_class": None,
        "is_async": False,
    }


def make_call(caller_file, caller_name, targets, lineno=10):
    return {
        "caller_file": caller_file,
        "caller_qualified_name": caller_name,
        "call_name": targets[0]["qualified_name"] if targets else "unknown",
        "lineno": lineno,
        "candidate_targets": targets,
        "resolution_method": "direct_import",
    }


def test_build_function_call_graph_basic():
    definitions = [
        make_definition("a.py", "main", 1),
        make_definition("b.py", "helper", 1),
    ]

    call_sites = [
        make_call(
            "a.py",
            "main",
            [{
                "kind": "function",
                "file": "b.py",
                "qualified_name": "helper",
                "lineno": 1,
            }],
        )
    ]

    result = _build_function_call_graph(
        definitions,
        call_sites,
    )

    assert len(result["nodes"]) == 2
    assert len(result["edges"]) == 1

    edge = result["edges"][0]

    assert edge["call_count"] == 1
    assert edge["calls"][0]["call_name"] == "helper"

    assert result["summary"]["cross_file_call_count"] == 1
    assert result["summary"]["resolved_function_call_site_count"] == 1


def test_build_function_call_graph_multiple_calls():
    definitions = [
        make_definition("main.py", "main", 1),
        make_definition("main.py", "helper", 20),
    ]

    target = {
        "kind": "function",
        "file": "main.py",
        "qualified_name": "helper",
        "lineno": 20,
    }

    call_sites = [
        make_call("main.py", "main", [target], 5),
        make_call("main.py", "main", [target], 8),
    ]

    result = _build_function_call_graph(
        definitions,
        call_sites,
    )

    assert len(result["edges"]) == 1
    assert result["edges"][0]["call_count"] == 2
    assert result["summary"]["function_call_reference_count"] == 2


def test_build_function_call_graph_ambiguous_targets():
    definitions = [
        make_definition("main.py", "main", 1),
        make_definition("one.py", "helper", 1),
        make_definition("two.py", "helper", 1),
    ]

    call_sites = [
        make_call(
            "main.py",
            "main",
            [
                {
                    "kind": "function",
                    "file": "one.py",
                    "qualified_name": "helper",
                    "lineno": 1,
                },
                {
                    "kind": "function",
                    "file": "two.py",
                    "qualified_name": "helper",
                    "lineno": 1,
                },
            ],
        )
    ]

    result = _build_function_call_graph(
        definitions,
        call_sites,
    )

    assert len(result["edges"]) == 2
    assert result["summary"]["ambiguous_function_call_site_count"] == 1

    for edge in result["edges"]:
        assert edge["calls"][0]["is_ambiguous"] is True
        assert edge["calls"][0]["candidate_target_count"] == 2


def test_build_function_call_graph_ignores_module_level_calls():
    definitions = [
        make_definition("main.py", "helper", 1),
    ]

    call_sites = [
        make_call(
            "main.py",
            "<module>",
            [{
                "kind": "function",
                "file": "main.py",
                "qualified_name": "helper",
                "lineno": 1,
            }],
        )
    ]

    result = _build_function_call_graph(
        definitions,
        call_sites,
    )

    assert result["edges"] == []
    assert result["summary"]["module_level_call_site_count"] == 1
