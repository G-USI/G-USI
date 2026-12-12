"""Registration module for the OpenAPI plugin."""

from pants.backend.python import target_types_rules
from pants.backend.python.dependency_inference import module_mapper
from pants.backend.python.util_rules import python_sources
from pants.core.goals.package import PackageFieldSet
from pants.core.util_rules.adhoc_process_support import (
    rules as adhoc_process_support_rules,
)
from pants.engine.rules import Rule
from pants.engine.target import GenerateSourcesRequest, InferDependenciesRequest
from pants.engine.unions import UnionRule

from gusi.pants.backend.openapi import contract
from gusi.pants.backend.openapi import package as package_mod
from gusi.pants.backend.openapi import rules as rules_mod
from gusi.pants.backend.openapi.contract import OpenApiSource
from gusi.pants.backend.openapi.package import OpenApiPackageFieldSet
from gusi.pants.backend.openapi.rules import (
    GenerateOpenApiFromPexRequest,
    InferOpenApiFromPexEntryPointDependency,
    OpenApiFromPexFieldSet,
)
from gusi.pants.backend.openapi.target_types import OpenApiFromPexTarget


def target_types():
    """Export target types to Pants."""
    return [OpenApiFromPexTarget]


def rules() -> list[Rule | UnionRule]:
    """Register build rules with Pants."""
    return [
        *contract.rules(),
        *rules_mod.rules(),
        *package_mod.rules(),
        *adhoc_process_support_rules(),
        *module_mapper.rules(),
        *python_sources.rules(),
        *target_types_rules.rules(),
        UnionRule(GenerateSourcesRequest, GenerateOpenApiFromPexRequest),
        UnionRule(InferDependenciesRequest, InferOpenApiFromPexEntryPointDependency),
        UnionRule(OpenApiSource, OpenApiFromPexFieldSet),
        UnionRule(PackageFieldSet, OpenApiPackageFieldSet),
    ]
