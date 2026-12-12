"""The producer at work: entry-point override, dependency inference, args, env, and validation."""

from textwrap import dedent

import pytest
from pants.engine.addresses import Address
from pants.engine.internals.scheduler import ExecutionError
from pants.engine.process import ProcessExecutionFailure
from pants.engine.target import InferredDependencies

from gusi.pants.backend.openapi.conftest import Project
from gusi.pants.backend.openapi.contract import InvalidOpenApiTarget, OpenApiDocument
from gusi.pants.backend.openapi.rules import (
    InferOpenApiFromPexEntryPointDependency,
    OpenApiFromPexEntryPointInferenceFieldSet,
    OpenApiFromPexFieldSet,
    sandbox_environment,
)

SEPARATE_EXPORT_SCRIPT = dedent(
    """\
    import json
    import os
    import sys
    from pathlib import Path


    def export_fn() -> None:
        seen = {k: v for k, v in os.environ.items() if k != "PATH"}
        doc = {
            "openapi": "3.1.0",
            "info": {"title": "overridden", "version": "0.1.0"},
            "paths": {},
            "x-env": seen,
            "x-argv": sys.argv[1:],
        }
        output = Path(os.environ.get("OPENAPI_OUTPUT", "openapi.json"))
        output.write_text(json.dumps(doc, indent=2) + "\\n", encoding="utf-8")


    if __name__ == "__main__":
        export_fn()
    """
)

FAILING_SCRIPT = dedent(
    """\
    raise RuntimeError("application exploded during export")
    """
)

SILENT_EXIT_ZERO_SCRIPT = dedent(
    """\
    import sys

    sys.exit(0)
    """
)

CHATTY_EXIT_ZERO_SCRIPT = dedent(
    """\
    import sys

    print("STDOUT-NOTE")
    sys.stderr.write("WHY-IT-STOPPED\\n")
    sys.exit(0)
    """
)


def test_omitted_entry_point_runs_pex_builtin_entry_point(project: Project) -> None:
    project.write()
    project.check_document(project.generate(), expected_argv=[])


def test_args_are_forwarded_to_builtin_entry_point(project: Project) -> None:
    project.write(
        target_declaration=dedent(
            """\
            openapi_from_pex(
                name="openapi",
                dependencies=[":fake"],
                args=["export-openapi", "--pretty"],
                extra_env_vars=["PLACEHOLDER=value"],
            )
            """
        )
    )
    project.check_document(
        project.generate(), expected_argv=["export-openapi", "--pretty"]
    )


def test_file_entry_point_overrides_failing_pex_and_infers_dependency(
    project: Project,
) -> None:
    # `:failing_bin` does NOT depend on `export_openapi.py`, and its own entry point exits 1.
    project.write(
        extra_files={"src/export_openapi.py": SEPARATE_EXPORT_SCRIPT},
        extra_build='python_sources(name="exporter", sources=["export_openapi.py"])\n',
        target_declaration=dedent(
            """\
            openapi_from_pex(
                name="openapi",
                entry_point="export_openapi.py",
                dependencies=[":failing_bin"],
                args=["--from-override"],
                extra_env_vars=["PLACEHOLDER=value"],
            )
            """
        ),
    )
    inferred = project.rule_runner.request(
        InferredDependencies,
        [
            InferOpenApiFromPexEntryPointDependency(
                OpenApiFromPexEntryPointInferenceFieldSet.create(project.target())
            )
        ],
    )
    assert Address(
        "src", relative_file_path="export_openapi.py", target_name="exporter"
    ) in set(inferred.include)
    project.check_document(
        project.generate(),
        expected_title="overridden",
        expected_argv=["--from-override"],
    )


def test_file_function_entry_point_calls_named_function(project: Project) -> None:
    project.write(
        extra_files={"src/export_openapi.py": SEPARATE_EXPORT_SCRIPT},
        extra_build='python_sources(name="exporter", sources=["export_openapi.py"])\n',
        target_declaration=dedent(
            """\
            openapi_from_pex(
                name="openapi",
                entry_point="export_openapi.py:export_fn",
                dependencies=[":failing_bin"],
                extra_env_vars=["PLACEHOLDER=value"],
            )
            """
        ),
    )
    project.check_document(project.generate(), expected_title="overridden")


@pytest.mark.parametrize(
    "entry_point",
    ["export_pkg.runner", "export_pkg.runner:export_fn"],
)
def test_dotted_module_and_callable_entry_points_infer_and_run(
    project: Project, entry_point: str
) -> None:
    project.write(
        extra_files={
            "src/export_pkg/runner.py": SEPARATE_EXPORT_SCRIPT,
            "src/export_pkg/BUILD": 'python_sources(name="runner")\n',
        },
        target_declaration=dedent(
            f"""\
            openapi_from_pex(
                name="openapi",
                entry_point={entry_point!r},
                dependencies=[":failing_bin"],
                extra_env_vars=["PLACEHOLDER=value"],
            )
            """
        ),
    )
    inferred = project.rule_runner.request(
        InferredDependencies,
        [
            InferOpenApiFromPexEntryPointDependency(
                OpenApiFromPexEntryPointInferenceFieldSet.create(project.target())
            )
        ],
    )
    assert Address(
        "src/export_pkg", relative_file_path="runner.py", target_name="runner"
    ) in set(inferred.include)
    project.check_document(project.generate(), expected_title="overridden")


def test_the_seam_reaches_the_producer(project: Project) -> None:
    project.write()
    expected = project.content(project.generate().snapshot.digest)
    field_set = OpenApiFromPexFieldSet.create(project.target())
    document = project.rule_runner.request(OpenApiDocument, [field_set])
    assert project.content(document.snapshot.digest) == expected


def test_plugin_env_overrides_and_blocks_pex_hijack_vars(project: Project) -> None:
    project.write(
        target_declaration=dedent(
            """\
            openapi_from_pex(
                name="openapi",
                dependencies=[":fake"],
                extra_env_vars=[
                    "PLACEHOLDER=value",
                    "PEX_INTERPRETER=1",
                    "PEX_SCRIPT=nonexistent",
                    "PEX_MODULE=nonexistent.mod",
                    "PEX_ROOT=elsewhere",
                    "OPENAPI_OUTPUT=wrong.json",
                ],
            )
            """
        )
    )
    project.check_document(project.generate())


def test_sandbox_environment_applies_plugin_overrides_and_extra_sys_path(
    project: Project,
) -> None:
    project.write(
        target_declaration=dedent(
            """\
            openapi_from_pex(
                name="openapi",
                dependencies=[":fake"],
                extra_env_vars=[
                    "PLACEHOLDER=value",
                    "PEX_INTERPRETER=1",
                    "PEX_SCRIPT=evil",
                    "PEX_MODULE=evil:fn",
                    "PEX_ROOT=elsewhere",
                    "OPENAPI_OUTPUT=other.json",
                ],
            )
            """
        )
    )
    env_override = sandbox_environment(
        project.target(),
        {"FROM_THE_PEX": "kept", "PEX_EXTRA_SYS_PATH": "{chroot}/existing"},
        entry_point_spec="pkg.export:main",
        extra_source_roots=(".", "src/python", "."),
    )
    assert dict(env_override) == {
        "FROM_THE_PEX": "kept",
        "PLACEHOLDER": "value",
        "PEX_EXTRA_SYS_PATH": "{chroot}/existing:{chroot}:{chroot}/src/python",
        "OPENAPI_OUTPUT": "openapi.json",
        "PEX_ROOT": "../.cache/pex_root",
        "PEX_MODULE": "pkg.export:main",
    }

    env_default = sandbox_environment(project.target(), {"FROM_THE_PEX": "kept"})
    assert "PEX_MODULE" not in env_default
    assert "PEX_INTERPRETER" not in env_default
    assert "PEX_SCRIPT" not in env_default
    assert env_default["OPENAPI_OUTPUT"] == "openapi.json"


@pytest.mark.parametrize(
    "dependencies, found",
    [("[]", "found none"), ('[":fake", ":second"]', "src:fake, src:second")],
)
def test_a_target_needs_exactly_one_pex(
    project: Project, dependencies: str, found: str
) -> None:
    project.write(
        target_declaration=(
            f"openapi_from_pex(name='openapi', dependencies={dependencies})\n"
        )
    )
    with pytest.raises(
        ExecutionError, match=f"needs exactly one `pex_binary`.*{found}"
    ) as stopped:
        project.generate()
    assert any(
        isinstance(error, InvalidOpenApiTarget)
        for error in stopped.value.wrapped_exceptions
    )


def test_a_failing_entry_point_surfaces_once_without_output_glob_noise(
    project: Project, caplog: pytest.LogCaptureFixture
) -> None:
    project.write(script_source=FAILING_SCRIPT)
    with pytest.raises(
        ExecutionError, match="application exploded during export"
    ) as stopped:
        project.generate()
    assert any(
        isinstance(error, ProcessExecutionFailure)
        for error in stopped.value.wrapped_exceptions
    )
    assert "output globs were unused" not in caplog.text
    assert "outputs_match_mode" not in caplog.text
    assert "application exploded during export" not in caplog.text
    assert "Process 'Running " not in str(stopped.value)


def test_an_application_that_exits_without_writing_the_document_is_named(
    project: Project,
) -> None:
    project.write(script_source=SILENT_EXIT_ZERO_SCRIPT)
    with pytest.raises(ExecutionError, match="exited without writing") as stopped:
        project.generate()
    assert any(
        isinstance(error, InvalidOpenApiTarget)
        for error in stopped.value.wrapped_exceptions
    )


def test_an_application_that_exits_0_without_writing_shows_its_output_once(
    project: Project, caplog: pytest.LogCaptureFixture
) -> None:
    project.write(script_source=CHATTY_EXIT_ZERO_SCRIPT)
    with pytest.raises(ExecutionError, match="exited without writing") as stopped:
        project.generate()
    assert any(
        isinstance(error, InvalidOpenApiTarget)
        for error in stopped.value.wrapped_exceptions
    )
    rendered = str(stopped.value)
    assert "WHY-IT-STOPPED" in rendered
    assert "STDOUT-NOTE" in rendered
    assert rendered.count("WHY-IT-STOPPED") == 1
    assert "WHY-IT-STOPPED" not in caplog.text
    assert "STDOUT-NOTE" not in caplog.text


def test_invalid_openapi_document_fails_validation_with_path_and_reason(
    project: Project,
) -> None:
    project.write(
        script_source=dedent(
            """\
            import json
            from pathlib import Path

            Path("openapi.json").write_text(
                json.dumps({"openapi": "3.1.0", "info": {"title": "t"}, "paths": {}}),
                encoding="utf-8",
            )
            """
        )
    )
    with pytest.raises(ExecutionError, match="info.*version") as stopped:
        project.generate()
    assert any(
        isinstance(error, InvalidOpenApiTarget)
        for error in stopped.value.wrapped_exceptions
    )


def test_nan_json_document_fails_validation(project: Project) -> None:
    project.write(
        script_source=dedent(
            """\
            import json
            from pathlib import Path

            Path("openapi.json").write_text(
                json.dumps(
                    {
                        "openapi": "3.1.0",
                        "info": {"title": "t", "version": "1.0"},
                        "paths": {},
                        "x-bad": float("nan"),
                    }
                ),
                encoding="utf-8",
            )
            """
        )
    )
    with pytest.raises(ExecutionError, match="NaN") as stopped:
        project.generate()
    assert any(
        isinstance(error, InvalidOpenApiTarget)
        for error in stopped.value.wrapped_exceptions
    )


def test_unknown_openapi_version_fails_validation_naming_it(project: Project) -> None:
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
    with pytest.raises(ExecutionError, match="'4.0.0'") as stopped:
        project.generate()
    assert any(
        isinstance(error, InvalidOpenApiTarget)
        for error in stopped.value.wrapped_exceptions
    )
