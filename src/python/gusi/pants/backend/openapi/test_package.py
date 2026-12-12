"""Tests for the package rule: the first consumer of the OpenAPI seam."""

import ast
from pathlib import Path
from textwrap import dedent

import pytest
from pants.core.goals.package import BuiltPackage
from pants.engine.internals.scheduler import ExecutionError

from gusi.pants.backend.openapi import package
from gusi.pants.backend.openapi.conftest import Project
from gusi.pants.backend.openapi.contract import OUTPUT_FILENAME, InvalidOpenApiTarget
from gusi.pants.backend.openapi.package import OpenApiPackageFieldSet

PACKAGE = Path(package.__file__)


def imported_modules() -> set[str]:
    tree = ast.parse(PACKAGE.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_the_package_module_imports_nothing_from_the_producer() -> None:
    plugin_imports = {
        name
        for name in imported_modules()
        if name == "gusi" or name.startswith("gusi.")
    }
    assert plugin_imports == {"gusi.pants.backend.openapi.contract"}, plugin_imports


def test_the_package_rule_writes_the_document_under_its_output_path(
    project: Project,
) -> None:
    project.write()
    expected = project.content(project.generate().snapshot.digest)[OUTPUT_FILENAME]
    field_set = OpenApiPackageFieldSet.create(project.target())
    built = project.rule_runner.request(BuiltPackage, [field_set])
    assert built.artifacts[0].relpath == "src/openapi.json"
    assert project.content(built.digest) == {"src/openapi.json": expected}


def test_the_package_rule_honours_the_file_name_of_an_output_path(
    project: Project,
) -> None:
    project.write(
        target_declaration=dedent(
            """\
            openapi_from_pex(
                name="openapi",
                dependencies=[":fake"],
                output_path="docs/contract.json",
            )
            """
        )
    )
    expected = project.content(project.generate().snapshot.digest)[OUTPUT_FILENAME]
    field_set = OpenApiPackageFieldSet.create(project.target())
    built = project.rule_runner.request(BuiltPackage, [field_set])
    assert built.artifacts[0].relpath == "docs/contract.json"
    assert project.content(built.digest) == {"docs/contract.json": expected}


def test_the_package_rule_honours_an_output_path_without_a_directory(
    project: Project,
) -> None:
    project.write(
        target_declaration=dedent(
            """\
            openapi_from_pex(
                name="openapi",
                dependencies=[":fake"],
                output_path="openapi.json",
            )
            """
        )
    )
    expected = project.content(project.generate().snapshot.digest)[OUTPUT_FILENAME]
    field_set = OpenApiPackageFieldSet.create(project.target())
    built = project.rule_runner.request(BuiltPackage, [field_set])
    assert built.artifacts[0].relpath == "openapi.json"
    assert project.content(built.digest) == {OUTPUT_FILENAME: expected}


@pytest.mark.parametrize(
    "output_path", ["../escape.json", "/escape.json", ".", "outdir/", "sub/.."]
)
def test_the_package_rule_refuses_an_output_path_that_is_not_a_file_inside_the_output_directory(
    project: Project, output_path: str
) -> None:
    project.write(
        target_declaration=(
            f"openapi_from_pex(name='openapi', dependencies=[':fake'], output_path={output_path!r})\n"
        )
    )
    field_set = OpenApiPackageFieldSet.create(project.target())
    with pytest.raises(
        ExecutionError, match="must be a file inside the output directory"
    ) as stopped:
        project.rule_runner.request(BuiltPackage, [field_set])
    assert repr(output_path) in str(stopped.value)
    assert any(
        isinstance(error, InvalidOpenApiTarget)
        for error in stopped.value.wrapped_exceptions
    )


def test_the_package_rule_never_produces_an_invalid_openapi_document(
    project: Project,
) -> None:
    project.write(
        script_source=dedent(
            """\
            import json
            from pathlib import Path

            Path("openapi.json").write_text(
                json.dumps({"openapi": "4.0.0", "info": {"title": "t", "version": "1"}, "paths": {}}),
                encoding="utf-8",
            )
            """
        )
    )
    field_set = OpenApiPackageFieldSet.create(project.target())
    with pytest.raises(ExecutionError, match="'4.0.0'") as stopped:
        project.rule_runner.request(BuiltPackage, [field_set])
    assert any(
        isinstance(error, InvalidOpenApiTarget)
        for error in stopped.value.wrapped_exceptions
    )
