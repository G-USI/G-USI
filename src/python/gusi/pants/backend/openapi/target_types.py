"""Target types for the OpenAPI plugin."""

from collections.abc import Iterable

from pants.backend.python.target_types import EntryPointField
from pants.core.environments.target_types import EnvironmentField
from pants.core.goals.package import OutputPathField
from pants.engine.addresses import Address
from pants.engine.target import (
    COMMON_TARGET_FIELDS,
    Dependencies,
    InvalidFieldException,
    StringSequenceField,
    Target,
)

from gusi.pants.backend.openapi.contract import OpenApiSourcesField


class OpenApiEntryPointField(EntryPointField):
    """Optional entry point override for the PEX, using standard Pants syntax."""

    help = (
        "Optional entry point override for the `pex_binary`, using standard Pants syntax: "
        "`export_openapi.py`, `api.py:export_openapi`, `pkg.mod`, or `pkg.mod:func`. "
        "When set, overrides the PEX's built-in entry point via `PEX_MODULE`, infers the "
        "dependency on the owning source target, and mounts any extra sources into the sandbox. "
        "When omitted, runs the `pex_binary`'s own built-in entry point (for a dedicated "
        "exporter PEX or a service CLI invoked via `args`)."
    )


class OpenApiArgsField(StringSequenceField):
    """Optional command-line arguments forwarded to the PEX process."""

    alias = "args"
    default = ()
    help = (
        "Optional command-line arguments forwarded to the PEX process "
        "(for example, `['export-openapi']`)."
    )


class OpenApiExtraEnvVarsField(StringSequenceField):
    """Environment variables the entry point needs to construct the document, as `NAME=value`.

    An entry without a name or without `=` is rejected: this field never takes a value from the
    Pants process's environment. The plugin owns `PEX_ROOT`, `OPENAPI_OUTPUT`, and `PEX_MODULE`,
    and strips `PEX_INTERPRETER` and `PEX_SCRIPT`.
    """

    alias = "extra_env_vars"
    default = ()
    help = (
        "Environment variables the entry point needs to construct the OpenAPI document, each as "
        "`NAME=value`. The plugin owns `PEX_ROOT`, `OPENAPI_OUTPUT`, and `PEX_MODULE` and strips "
        "`PEX_INTERPRETER` and `PEX_SCRIPT`. Placeholder values only: they are stored in clear "
        "text here and reach the process environment and whatever it prints or renders into the "
        "document. Never credentials."
    )

    @classmethod
    def compute_value(
        cls, raw_value: Iterable[str] | None, address: Address
    ) -> tuple[str, ...]:
        value = super().compute_value(raw_value, address) or ()
        malformed = [
            entry for entry in value if "=" not in entry or entry.startswith("=")
        ]
        if malformed:
            listed = ", ".join(repr(entry) for entry in malformed)
            raise InvalidFieldException(
                f"The `extra_env_vars` field in target {address} takes `NAME=value` entries only."
                f" These are not: {listed}."
            )
        return value


class OpenApiFromPexTarget(Target):
    """An OpenAPI document produced by running a PEX and validating its `openapi.json` output."""

    alias = "openapi_from_pex"
    help = (
        "Produce and validate an OpenAPI document by running a `pex_binary` (optionally "
        "overriding its `entry_point` and forwarding `args`). The entry point must write "
        "`openapi.json` (also provided in `OPENAPI_OUTPUT`). Depends on exactly one `pex_binary`."
    )
    core_fields = (
        *COMMON_TARGET_FIELDS,
        Dependencies,
        OpenApiEntryPointField,
        OpenApiArgsField,
        OpenApiExtraEnvVarsField,
        OpenApiSourcesField,
        OutputPathField,
        EnvironmentField,
    )
