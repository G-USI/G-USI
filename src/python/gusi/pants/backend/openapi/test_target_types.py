"""Tests for the OpenAPI target's fields and BUILD-time validation."""

import pytest
from pants.backend.python.target_types import EntryPoint
from pants.engine.addresses import Address
from pants.engine.internals.scheduler import ExecutionError
from pants.engine.target import InvalidTargetException

from gusi.pants.backend.openapi.conftest import Project
from gusi.pants.backend.openapi.target_types import (
    OpenApiArgsField,
    OpenApiEntryPointField,
    OpenApiExtraEnvVarsField,
)


@pytest.mark.parametrize("entry", ["BARE", "=value"])
def test_an_entry_of_extra_env_vars_without_a_name_or_a_value_is_rejected(
    project: Project, entry: str
) -> None:
    project.write(
        target_declaration=(
            f"openapi_from_pex(name='openapi', dependencies=[':fake'], extra_env_vars=['{entry}'])\n"
        )
    )
    with pytest.raises(
        ExecutionError, match="takes `NAME=value` entries only"
    ) as stopped:
        project.target()
    assert any(
        isinstance(error, InvalidTargetException)
        for error in stopped.value.wrapped_exceptions
    )


def test_no_extra_env_vars_means_none() -> None:
    assert OpenApiExtraEnvVarsField.compute_value(None, Address("src")) == ()


def test_an_empty_value_is_a_value() -> None:
    assert OpenApiExtraEnvVarsField.compute_value(["EMPTY="], Address("src")) == (
        "EMPTY=",
    )


def test_entry_point_defaults_to_none() -> None:
    assert OpenApiEntryPointField.compute_value(None, Address("src")) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("export_openapi.py", EntryPoint("export_openapi.py")),
        ("api.py:export_openapi", EntryPoint("api.py", "export_openapi")),
        ("pkg.mod", EntryPoint("pkg.mod")),
        ("pkg.mod:func", EntryPoint("pkg.mod", "func")),
    ],
)
def test_entry_point_parses_standard_pants_forms(
    raw: str, expected: EntryPoint
) -> None:
    assert OpenApiEntryPointField.compute_value(raw, Address("src")) == expected


@pytest.mark.parametrize("raw", ["", "   ", ":func", "a:b:c"])
def test_malformed_entry_point_is_rejected_at_build_parse(
    project: Project, raw: str
) -> None:
    project.write(
        target_declaration=(
            f"openapi_from_pex(name='openapi', dependencies=[':fake'], entry_point={raw!r})\n"
        )
    )
    with pytest.raises(ExecutionError) as stopped:
        project.target()
    assert any(
        isinstance(error, InvalidTargetException)
        for error in stopped.value.wrapped_exceptions
    )


def test_args_default_to_empty_tuple() -> None:
    assert OpenApiArgsField.compute_value(None, Address("src")) == ()


def test_args_accept_sequence_of_strings() -> None:
    assert OpenApiArgsField.compute_value(
        ["export-openapi", "--pretty"], Address("src")
    ) == ("export-openapi", "--pretty")
