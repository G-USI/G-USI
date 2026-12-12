"""Tests for OpenAPI specification validation and version enforcement."""

import json
from typing import Any

import pytest
from pants.engine.addresses import Address

from gusi.pants.backend.openapi.contract import InvalidOpenApiTarget
from gusi.pants.backend.openapi.validation import validate_openapi_document

ADDRESS = Address("src", target_name="openapi")


def encode(document: Any) -> bytes:
    return (json.dumps(document, indent=2) + "\n").encode("utf-8")


@pytest.mark.parametrize("version", ["3.0.3", "3.1.0", "3.2.0"])
def test_accepts_minimal_valid_documents_for_supported_versions(version: str) -> None:
    document = {
        "openapi": version,
        "info": {"title": "example", "version": "1.0.0"},
        "paths": {},
    }
    validate_openapi_document(encode(document), ADDRESS)


def test_invalid_document_fails_with_path_and_reason() -> None:
    document = {
        "openapi": "3.1.0",
        "info": {"title": "example", "version": "1.0.0"},
        "paths": {"/items": {"get": {"responses": {}}}},
    }
    with pytest.raises(InvalidOpenApiTarget) as stopped:
        validate_openapi_document(encode(document), ADDRESS)
    message = str(stopped.value)
    assert "paths -> /items -> get -> responses" in message
    assert "non-empty" in message


def test_invalid_root_field_fails_with_path_and_reason() -> None:
    document = {
        "openapi": "3.1.0",
        "info": {"title": "example"},
        "paths": {},
    }
    with pytest.raises(InvalidOpenApiTarget) as stopped:
        validate_openapi_document(encode(document), ADDRESS)
    message = str(stopped.value)
    assert "info" in message
    assert "version" in message


@pytest.mark.parametrize("version", ["4.0.0", "3.3.0", "2.0", ""])
def test_unknown_openapi_version_fails_naming_it(version: str) -> None:
    document = {
        "openapi": version,
        "info": {"title": "example", "version": "1.0.0"},
        "paths": {},
    }
    with pytest.raises(InvalidOpenApiTarget) as stopped:
        validate_openapi_document(encode(document), ADDRESS)
    message = str(stopped.value)
    assert repr(version) in message
    assert "3.0" in message and "3.1" in message and "3.2" in message


def test_non_string_openapi_version_fails_naming_it() -> None:
    document = {
        "openapi": 3.1,
        "info": {"title": "example", "version": "1.0.0"},
        "paths": {},
    }
    with pytest.raises(InvalidOpenApiTarget, match="3.1"):
        validate_openapi_document(encode(document), ADDRESS)


def test_missing_openapi_version_fails() -> None:
    document = {"info": {"title": "example", "version": "1.0.0"}, "paths": {}}
    with pytest.raises(InvalidOpenApiTarget, match="missing.*openapi"):
        validate_openapi_document(encode(document), ADDRESS)


def test_swagger_2_document_is_refused_naming_version() -> None:
    document = {
        "swagger": "2.0",
        "info": {"title": "legacy", "version": "1.0.0"},
        "paths": {},
    }
    with pytest.raises(InvalidOpenApiTarget, match="2.0"):
        validate_openapi_document(encode(document), ADDRESS)


def test_invalid_json_is_refused() -> None:
    with pytest.raises(InvalidOpenApiTarget, match="not valid JSON"):
        validate_openapi_document(b"{not json", ADDRESS)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_non_standard_json_constants_are_refused(constant: str) -> None:
    raw = (
        f'{{"openapi": "3.1.0", "info": {{"title": "t", "version": "1.0"}}, '
        f'"paths": {{}}, "x-val": {constant}}}\n'
    ).encode("utf-8")
    with pytest.raises(InvalidOpenApiTarget, match=constant):
        validate_openapi_document(raw, ADDRESS)


def test_non_object_json_is_refused() -> None:
    with pytest.raises(InvalidOpenApiTarget, match="JSON object.*list"):
        validate_openapi_document(b"[]\n", ADDRESS)


def test_broken_internal_ref_is_refused() -> None:
    document = {
        "openapi": "3.1.0",
        "info": {"title": "example", "version": "1.0.0"},
        "paths": {"/items": {"$ref": "#/components/pathItems/Missing"}},
    }
    with pytest.raises(InvalidOpenApiTarget) as stopped:
        validate_openapi_document(encode(document), ADDRESS)
    assert "'#/components/pathItems/Missing'" in str(stopped.value)


def test_broken_anchor_ref_is_refused() -> None:
    document = {
        "openapi": "3.1.0",
        "info": {"title": "example", "version": "1.0.0"},
        "paths": {
            "/items": {
                "get": {
                    "responses": {
                        "200": {
                            "description": "ok",
                            "content": {
                                "application/json": {"schema": {"$ref": "#badref"}}
                            },
                        }
                    }
                }
            }
        },
    }
    with pytest.raises(InvalidOpenApiTarget) as stopped:
        validate_openapi_document(encode(document), ADDRESS)
    assert "'#badref'" in str(stopped.value)


def test_broken_external_ref_is_refused() -> None:
    document = {
        "openapi": "3.1.0",
        "info": {"title": "example", "version": "1.0.0"},
        "paths": {"/items": {"$ref": "./missing.yaml#/components/pathItems/Items"}},
    }
    with pytest.raises(InvalidOpenApiTarget) as stopped:
        validate_openapi_document(encode(document), ADDRESS)
    assert "'./missing.yaml#/components/pathItems/Items'" in str(stopped.value)


def test_unexpected_validator_bug_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    import openapi_spec_validator

    def explode(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("internal validator bug")

    monkeypatch.setattr(openapi_spec_validator, "validate", explode)
    document = {
        "openapi": "3.1.0",
        "info": {"title": "example", "version": "1.0.0"},
        "paths": {},
    }
    with pytest.raises(RuntimeError, match="internal validator bug"):
        validate_openapi_document(encode(document), ADDRESS)
