"""The package rule: the first consumer of the OpenAPI seam."""

from dataclasses import dataclass
from pathlib import PurePosixPath

from pants.core.goals.package import (
    BuiltPackage,
    BuiltPackageArtifact,
    OutputPathField,
    PackageFieldSet,
)
from pants.engine.environment import EnvironmentName
from pants.engine.fs import CreateDigest, FileContent
from pants.engine.internals.graph import find_valid_field_sets, resolve_target
from pants.engine.intrinsics import create_digest, get_digest_contents
from pants.engine.rules import collect_rules, implicitly, rule
from pants.engine.target import FieldSetsPerTargetRequest, WrappedTargetRequest

from gusi.pants.backend.openapi.contract import (
    OUTPUT_FILENAME,
    InvalidOpenApiTarget,
    OpenApiSource,
    OpenApiSourcesField,
    openapi_document,
)


@dataclass(frozen=True)
class OpenApiPackageFieldSet(PackageFieldSet):
    required_fields = (OpenApiSourcesField, OutputPathField)

    output_path: OutputPathField


@rule(desc="Packaging the OpenAPI document")
async def package_openapi(
    field_set: OpenApiPackageFieldSet, environment_name: EnvironmentName
) -> BuiltPackage:
    raw_output_path = field_set.output_path.value or ""
    relpath = field_set.output_path.value_or_default(file_ending="json")
    path = PurePosixPath(relpath)
    if (
        raw_output_path.endswith(("/", "/.", "/.."))
        or not path.name
        or path.is_absolute()
        or ".." in path.parts
    ):
        raise InvalidOpenApiTarget(
            field_set.address,
            f"its `output_path` must be a file inside the output directory; got {raw_output_path!r}.",
        )
    # The environment is in scope under `PackageFieldSet`: that is what lets the seam below be
    # called, and what tells the producer where it runs.
    wrapped = await resolve_target(
        WrappedTargetRequest(field_set.address, description_of_origin="<infallible>"),
        **implicitly(),
    )
    sources = await find_valid_field_sets(
        FieldSetsPerTargetRequest(OpenApiSource, (wrapped.target,)),
        **implicitly(),
    )
    if len(sources.field_sets) != 1:
        raise InvalidOpenApiTarget(
            field_set.address,
            f"expected one OpenAPI producer for this target; found {len(sources.field_sets)}.",
        )
    document = await openapi_document(
        **implicitly(
            {
                sources.field_sets[0]: OpenApiSource,
                environment_name: EnvironmentName,
            }
        )
    )
    document_files = await get_digest_contents(document.snapshot.digest)
    content = next(f.content for f in document_files if f.path == OUTPUT_FILENAME)
    digest = await create_digest(
        CreateDigest((FileContent(relpath, content, is_executable=False),))
    )
    return BuiltPackage(digest, (BuiltPackageArtifact(relpath=relpath),))


def rules():
    return collect_rules()
