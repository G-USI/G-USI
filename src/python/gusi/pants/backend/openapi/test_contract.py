"""Tests for the contract module: it must stand on its own."""

import ast
from pathlib import Path

from gusi.pants.backend.openapi import contract

CONTRACT = Path(contract.__file__)


def imported_modules() -> set[str]:
    tree = ast.parse(CONTRACT.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_the_contract_imports_nothing_from_the_producer() -> None:
    imports_of_the_plugin = {
        name
        for name in imported_modules()
        if name == "gusi" or name.startswith("gusi.")
    }
    assert imports_of_the_plugin == set(), imports_of_the_plugin
