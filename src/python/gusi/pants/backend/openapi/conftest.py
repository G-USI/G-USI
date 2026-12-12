"""Shared fixtures for the OpenAPI backend's tests: stdlib scripts, fake pexes, and rules."""

import json
from textwrap import dedent

import pytest
from pants.backend.plugin_development.pants_requirements import (
    PantsRequirementsTargetGenerator,
    rules as pants_requirements_rules,
)
from pants.backend.python import target_types_rules
from pants.backend.python.dependency_inference import module_mapper
from pants.backend.python.goals import package_pex_binary, run_pex_binary
from pants.backend.python.target_types import (
    PexBinary,
    PythonSourceTarget,
    PythonSourcesGeneratorTarget,
)
from pants.backend.python.util_rules import pex_from_targets, python_sources
from pants.core.environments.target_types import LocalWorkspaceEnvironmentTarget
from pants.core.goals.package import BuiltPackage
from pants.core.target_types import rules as core_target_type_rules
from pants.core.util_rules import source_files
from pants.engine.addresses import Address
from pants.engine.fs import EMPTY_SNAPSHOT, Digest, DigestContents
from pants.engine.target import GeneratedSources, InferredDependencies, Target
from pants.testutil.python_rule_runner import PythonRuleRunner
from pants.testutil.rule_runner import QueryRule

from gusi.pants.backend.openapi import register
from gusi.pants.backend.openapi.contract import OUTPUT_FILENAME, OpenApiDocument
from gusi.pants.backend.openapi.package import OpenApiPackageFieldSet
from gusi.pants.backend.openapi.rules import (
    GenerateOpenApiFromPexRequest,
    InferOpenApiFromPexEntryPointDependency,
    OpenApiFromPexFieldSet,
)
from gusi.pants.backend.openapi.target_types import OpenApiFromPexTarget

SPEC_PATH = "src"

# Variables the application sees besides its own: the shell wrapper's, pex's, and the plugin's.
WRAPPER_AND_PEX_VARIABLES = frozenset(
    {
        "LC_CTYPE",
        "OLDPWD",
        "OPENAPI_OUTPUT",
        "PEX",
        "PEX_EXTRA_SYS_PATH",
        "PWD",
        "PYTHONPATH",
        "SHLVL",
        "_",
        "_PEX_CACHE_ACCESS_LOCK",
        "__PEX_EXTRA_SYS_PATH__",
    }
)

# A plain stdlib script with zero web framework imports. It writes a valid OpenAPI 3.1.0
# document to $OPENAPI_OUTPUT recording its sandbox env (except PATH) and sys.argv[1:].
DEFAULT_SCRIPT = dedent(
    """\
    import json
    import os
    import sys
    from pathlib import Path


    def main() -> None:
        seen = {k: v for k, v in os.environ.items() if k != "PATH"}
        doc = {
            "openapi": "3.1.0",
            "info": {"title": "fake", "version": "0.1.0"},
            "paths": {},
            "x-env": seen,
            "x-argv": sys.argv[1:],
        }
        output = Path(os.environ.get("OPENAPI_OUTPUT", "openapi.json"))
        output.write_text(json.dumps(doc, indent=2) + "\\n", encoding="utf-8")


    if __name__ == "__main__":
        main()
    """
)

# A failing built-in entry point used to prove `entry_point` overrides `:failing_bin` completely.
FAILING_BUILTIN_SCRIPT = dedent(
    """\
    import sys

    sys.exit("built-in entry point must not run when overridden")
    """
)

# Everything but the `openapi_from_pex` target, which each test writes for itself.
SUPPORTING_TARGETS = dedent(
    """\
    python_sources(name="scripts", sources=["default_entry.py"])

    python_sources(name="failing_src", sources=["failing_entry.py"])

    pex_binary(
        name="fake",
        entry_point="default_entry.py",
        dependencies=[":scripts"],
        include_requirements=False,
    )

    pex_binary(
        name="second",
        entry_point="default_entry.py",
        dependencies=[":scripts"],
        include_requirements=False,
    )

    pex_binary(
        name="failing_bin",
        entry_point="failing_entry.py",
        dependencies=[":failing_src"],
        include_requirements=False,
    )
    """
)

DEFAULT_TARGET = dedent(
    """\
    openapi_from_pex(
        name="openapi",
        dependencies=[":fake"],
        extra_env_vars=["PLACEHOLDER=value"],
    )
    """
)


@pytest.fixture
def rule_runner(monkeypatch: pytest.MonkeyPatch) -> PythonRuleRunner:
    # A variable of the Pants process that must never reach the application.
    monkeypatch.setenv("OPENAPI_LEAK_SENTINEL", "set-in-the-pants-process")
    rule_runner = PythonRuleRunner(
        rules=[
            *register.rules(),
            *core_target_type_rules(),
            *module_mapper.rules(),
            *package_pex_binary.rules(),
            *pants_requirements_rules(),
            *pex_from_targets.rules(),
            *python_sources.rules(),
            *run_pex_binary.rules(),
            *source_files.rules(),
            *target_types_rules.rules(),
            QueryRule(BuiltPackage, [OpenApiPackageFieldSet]),
            QueryRule(DigestContents, [Digest]),
            QueryRule(GeneratedSources, [GenerateOpenApiFromPexRequest]),
            QueryRule(InferredDependencies, [InferOpenApiFromPexEntryPointDependency]),
            QueryRule(OpenApiDocument, [OpenApiFromPexFieldSet]),
        ],
        target_types=[
            LocalWorkspaceEnvironmentTarget,
            OpenApiFromPexTarget,
            PantsRequirementsTargetGenerator,
            PexBinary,
            PythonSourceTarget,
            PythonSourcesGeneratorTarget,
        ],
        isolated_local_store=True,
    )
    rule_runner.set_options([], env_inherit={"PATH"})
    return rule_runner


class Project:
    """The fake project, written into the rule runner's workspace by `write`."""

    def __init__(self, rule_runner: PythonRuleRunner) -> None:
        self.rule_runner = rule_runner

    def write(
        self,
        *,
        script_source: str = DEFAULT_SCRIPT,
        target_declaration: str = DEFAULT_TARGET,
        extra_files: dict[str, str] | None = None,
        extra_build: str = "",
    ) -> None:
        files: dict[str, str] = {
            f"{SPEC_PATH}/default_entry.py": script_source,
            f"{SPEC_PATH}/failing_entry.py": FAILING_BUILTIN_SCRIPT,
            f"{SPEC_PATH}/BUILD": f"{SUPPORTING_TARGETS}\n{extra_build}\n{target_declaration}",
        }
        if extra_files:
            files.update(extra_files)
        self.rule_runner.write_files(files)

    def target(self) -> Target:
        return self.rule_runner.get_target(Address(SPEC_PATH, target_name="openapi"))

    def generate(self) -> GeneratedSources:
        return self.rule_runner.request(
            GeneratedSources,
            [GenerateOpenApiFromPexRequest(EMPTY_SNAPSHOT, self.target())],
        )

    def content(self, digest: Digest) -> dict[str, str]:
        files = self.rule_runner.request(DigestContents, [digest])
        return {fc.path: fc.content.decode() for fc in files}

    def check_document(
        self,
        result: GeneratedSources,
        *,
        expected_title: str = "fake",
        expected_argv: list[str] | None = None,
    ) -> dict[str, object]:
        """Parse the generated file and check what the script reported about its sandbox."""
        files = self.content(result.snapshot.digest)
        assert list(files) == [OUTPUT_FILENAME]
        document = json.loads(files[OUTPUT_FILENAME])
        assert document["openapi"] == "3.1.0"
        assert document["info"] == {"title": expected_title, "version": "0.1.0"}
        # The script saw the declared placeholder, OPENAPI_OUTPUT, and variables that only
        # the shell wrapper and pex own. Nothing of the Pants process's environment reached it.
        seen = document["x-env"]
        assert seen.get("PLACEHOLDER") == "value"
        assert seen.get("OPENAPI_OUTPUT") == OUTPUT_FILENAME
        assert "OPENAPI_LEAK_SENTINEL" not in seen
        assert set(seen) <= {"PLACEHOLDER", *WRAPPER_AND_PEX_VARIABLES}
        if expected_argv is not None:
            assert document["x-argv"] == expected_argv
        return document


@pytest.fixture
def project(rule_runner: PythonRuleRunner) -> Project:
    return Project(rule_runner)
