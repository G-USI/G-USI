"""OpenAPI specification validation using `openapi-spec-validator`."""

import json
from typing import NoReturn

from pants.engine.addresses import Address

from gusi.pants.backend.openapi.contract import OUTPUT_FILENAME, InvalidOpenApiTarget

SUPPORTED_VERSIONS_LABEL = "3.0, 3.1, 3.2"


def _reject_json_constant(constant: str) -> NoReturn:
    raise ValueError(f"non-standard JSON constant {constant!r} is not allowed")


def validate_openapi_document(raw_bytes: bytes, address: Address) -> None:
    """Validate serialized `openapi.json` bytes as an OpenAPI 3.0, 3.1, or 3.2 specification.

    Imports `openapi-spec-validator` lazily so Pants commands that do not build OpenAPI documents
    pay zero import overhead (~160 ms warm).
    """
    try:
        document = json.loads(
            raw_bytes.decode("utf-8"), parse_constant=_reject_json_constant
        )
    except (UnicodeDecodeError, ValueError) as error:
        raise InvalidOpenApiTarget(
            address, f"{OUTPUT_FILENAME} is not valid JSON: {error}"
        ) from error

    if not isinstance(document, dict):
        raise InvalidOpenApiTarget(
            address,
            f"{OUTPUT_FILENAME} must contain a JSON object; got {type(document).__name__}.",
        )

    try:
        from openapi_spec_validator import validate
        from openapi_spec_validator.validation.exceptions import OpenAPIValidationError
        from openapi_spec_validator.versions import (
            OPENAPIV30,
            OPENAPIV31,
            OPENAPIV32,
            get_spec_version,
        )
        from openapi_spec_validator.versions.exceptions import OpenAPIVersionNotFound
        from referencing.exceptions import NoSuchAnchor, PointerToNowhere, Unresolvable
    except ModuleNotFoundError as error:
        raise InvalidOpenApiTarget(
            address,
            "cannot import `openapi-spec-validator`; Pants normally installs it from "
            f"`requirements.txt` beside `gusi.pants.backend.openapi` ({error}).",
        ) from error

    if "openapi" not in document:
        if "swagger" in document:
            raise InvalidOpenApiTarget(
                address,
                f"unsupported OpenAPI version (found `swagger`: {document['swagger']!r}; "
                f"supported `openapi` versions: {SUPPORTED_VERSIONS_LABEL}).",
            )
        raise InvalidOpenApiTarget(
            address,
            f"OpenAPI document is missing the `openapi` version field "
            f"(supported: {SUPPORTED_VERSIONS_LABEL}).",
        )

    raw_version = document["openapi"]
    if not isinstance(raw_version, str):
        raise InvalidOpenApiTarget(
            address,
            f"unsupported OpenAPI version {raw_version!r} "
            f"(expected a string; supported: {SUPPORTED_VERSIONS_LABEL}).",
        )

    try:
        spec_version = get_spec_version(document)
    except OpenAPIVersionNotFound as error:
        raise InvalidOpenApiTarget(
            address,
            f"unsupported OpenAPI version {raw_version!r} "
            f"(supported: {SUPPORTED_VERSIONS_LABEL}).",
        ) from error

    if spec_version not in (OPENAPIV30, OPENAPIV31, OPENAPIV32):
        raise InvalidOpenApiTarget(
            address,
            f"unsupported OpenAPI version {raw_version!r} "
            f"(supported: {SUPPORTED_VERSIONS_LABEL}).",
        )

    try:
        validate(document)
    except OpenAPIValidationError as error:
        location = " -> ".join(str(part) for part in error.absolute_path) or "<root>"
        raise InvalidOpenApiTarget(
            address, f"invalid OpenAPI document at {location}: {error.message}"
        ) from error
    except PointerToNowhere as error:
        raise InvalidOpenApiTarget(
            address, f"unresolved OpenAPI `$ref` {f'#{error.ref}'!r}."
        ) from error
    except NoSuchAnchor as error:
        raise InvalidOpenApiTarget(
            address, f"unresolved OpenAPI `$ref` {f'#{error.anchor}'!r}."
        ) from error
    except Unresolvable as error:
        raise InvalidOpenApiTarget(
            address, f"unresolved OpenAPI `$ref` {error.ref!r}."
        ) from error
