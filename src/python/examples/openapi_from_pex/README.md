# `openapi_from_pex` Working Example

A minimal, placeholder-only FastAPI service demonstrating `gusi.pants.backend.openapi` with a function entry-point override (`api.py:export_openapi`).

See [the OpenAPI plugin README](../../gusi/pants/backend/openapi/README.md) for the full parameter reference, output contract, and other usage patterns (separate export script, CLI subcommand with `args`, etc.).

## Files

- `api.py` — Minimal FastAPI app (`Note` stdlib `@dataclass` response model and three GET routes: `/status`, `/notes`, `/notes/{note_id}`) plus `export_openapi()`, which writes `app.openapi()` as formatted JSON to `$OPENAPI_OUTPUT` (default `openapi.json`). Uses a stdlib `@dataclass` because `pydantic` is not a direct requirement of the plugin resolve (a pydantic `BaseModel` works identically in a consumer's service).
- `test_api.py` — Unit tests for the handlers and `export_openapi()`.
- `BUILD` — `pants tailor` output plus `pex_binary(name="bin", entry_point="api.py")` and `openapi_from_pex(name="openapi", entry_point="api.py:export_openapi", dependencies=[":bin"])`.

## Commands

```bash
# Run unit tests
pants test src/python/examples/openapi_from_pex::

# Package the validated OpenAPI document -> dist/src.python.examples.openapi_from_pex/openapi.json
pants package src/python/examples/openapi_from_pex:openapi

# Export via codegen -> dist/codegen/openapi.json (identical bytes)
pants export-codegen src/python/examples/openapi_from_pex:openapi
```
