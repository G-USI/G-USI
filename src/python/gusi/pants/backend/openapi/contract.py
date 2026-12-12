"""The contract between producers and consumers of an OpenAPI document."""

from dataclasses import dataclass

from pants.engine.addresses import Address
from pants.engine.environment import EnvironmentName
from pants.engine.fs import Snapshot
from pants.engine.rules import collect_rules, rule
from pants.engine.target import FieldSet, MultipleSourcesField
from pants.engine.unions import union

OUTPUT_FILENAME = "openapi.json"


class InvalidOpenApiTarget(ValueError):
    """The backend cannot produce or package the document of this target."""

    def __init__(self, address: Address, reason: str) -> None:
        super().__init__(f"the OpenAPI target at {address}: {reason}")
        self.address = address
        self.reason = reason


class OpenApiSourcesField(MultipleSourcesField):
    """Zero files: declared so that code generation applies to the target."""

    alias = "_sources"
    uses_source_roots = False
    expected_num_files = 0


@dataclass(frozen=True)
class OpenApiDocument:
    """The generated document: a snapshot with `openapi.json` at its root."""

    snapshot: Snapshot


@union(in_scope_types=[EnvironmentName])
class OpenApiSource(FieldSet):
    """Union base of every target that can produce an OpenAPI document.

    The environment is in scope, as in Pants' own goal-level unions, so that a producer is told
    which environment it runs for.
    """

    required_fields = (OpenApiSourcesField,)


@rule(polymorphic=True)
async def openapi_document(
    source: OpenApiSource, environment_name: EnvironmentName
) -> OpenApiDocument:
    """Produce the OpenAPI document for a target registered under `OpenApiSource`.

    A consumer finds its producers with `FieldSetsPerTargetRequest(OpenApiSource, targets)`
    and calls:

        openapi_document(**implicitly({field_set: OpenApiSource, environment_name: EnvironmentName}))

    The environment is passed explicitly; leaving it out fails the rule-graph check.
    """

    raise NotImplementedError()


def rules():
    return collect_rules()
