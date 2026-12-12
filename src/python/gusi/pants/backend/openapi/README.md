# OpenAPI Plugin for Pants

A framework-agnostic Pants backend plugin (`gusi.pants.backend.openapi`) that builds and validates an OpenAPI specification (`openapi.json`) by running a `pex_binary` in a sandbox, with an optional `entry_point` override and CLI `args`.

## Quick Start

Enable the backend in your `pants.toml` (no `[GLOBAL].plugins` entry is needed; Pants resolves `openapi-spec-validator` and `referencing` automatically from the `requirements.txt` beside this backend):

```toml
[GLOBAL]
pythonpath = ["%(buildroot)s/3rdparty/pants/g-usi/src/python"]
pants_ignore.add = ["3rdparty/pants/g-usi"]
backend_packages.add = ["gusi.pants.backend.openapi"]
```

Add an `openapi_from_pex` target beside your service's `pex_binary`:

```python
# src/python/myservice/BUILD
python_sources()

pex_binary(
    name="bin",
    entry_point="api.py",
)

openapi_from_pex(
    name="openapi",
    entry_point="export_openapi.py",
    dependencies=[":bin"],
)
```

Build the validated document:

```bash
pants package src/python/myservice:openapi
```

## How It Works

1. `openapi_from_pex()` depends on exactly one `pex_binary` (typically your service's existing production PEX).
2. When `entry_point` is set, Pants infers the dependency on the owning source target automatically:
   - File shorthands (`"export_openapi.py"`, `"api.py:export_openapi"`) resolve directly to the file's owner.
   - Dotted module paths (`"pkg.mod"`, `"pkg.mod:func"`) resolve via Python module mapping using the `pex_binary`'s resolve (or the default resolve).
3. Your production `pex_binary` does **not** need to depend on build-only export scripts. Any non-`pex_binary` dependencies of `openapi_from_pex` (such as `export_openapi.py` and its helpers) are mounted into the sandbox and exposed on `PEX_EXTRA_SYS_PATH`, and editing them invalidates `:openapi` automatically.
4. Pants runs the PEX in an isolated sandbox with `OPENAPI_OUTPUT="openapi.json"`, an isolated `PEX_ROOT` inside Pants' named cache (never touching `~/.cache/pex`), optional `args`, and optional `extra_env_vars` placeholders. When `entry_point` is set, `PEX_MODULE` overrides the PEX's built-in entry point.
5. Before any consumer (`package`, `export-codegen`, `test`, or a downstream `OpenApiSource` consumer) can see the artifact, Pants validates `openapi.json` once inside `generate_openapi_document` using `openapi-spec-validator`.

> Note on package layout: `PEX_EXTRA_SYS_PATH` appends mounted source roots after the PEX's own `sys.path`. Separate build-only export scripts sitting alongside a service work automatically in PEP 420 namespace packages (directories without `__init__.py`) or in their own package directory.

## Commands

### `pants package <target>`

Writes the validated document to `dist/<directory, slashes as dots>/<target name>.json` (or `dist/<output_path>` when `output_path` is set):

```bash
pants package src/python/examples/openapi_from_pex:openapi
# -> dist/src.python.examples.openapi_from_pex/openapi.json
```

### `pants export-codegen <target>`

Writes the generated `openapi.json` to `dist/codegen/openapi.json`:

```bash
pants export-codegen src/python/examples/openapi_from_pex:openapi
# -> dist/codegen/openapi.json
```

### Consuming in Tests or Downstream Rules

A `python_tests` target that lists `:openapi` in `dependencies` receives `openapi.json` at its sandbox root. Downstream Pants plugins (such as client code generators) consume documents through the `OpenApiSource` union seam (see [Plugin Internals](#plugin-internals)).

## Reference: `openapi_from_pex()` Parameters

| Param | Type | Default | Description |
|---|---|---|---|
| `dependencies` | `list[str]` | required | Must contain exactly one `pex_binary`. Extra source targets for `entry_point` are inferred automatically. |
| `entry_point` | `str \| None` | `None` | Optional PEX entry-point override (`"export_openapi.py"`, `"api.py:export_openapi"`, `"pkg.mod"`, or `"pkg.mod:func"`). Overrides the PEX via `PEX_MODULE`. When omitted, runs the PEX's own built-in entry point. |
| `args` | `list[str]` | `()` | Optional command-line arguments forwarded to the PEX process (e.g. `["export-openapi"]`). |
| `extra_env_vars` | `list[str]` | `()` | `NAME=value` placeholders needed to construct the document. Bare variable names are rejected so the host environment never leaks. Never put credentials here. |
| `output_path` | `str` | `${spec_path_normalized}/${target_name_normalized}${file_suffix}` | Relative file path under `dist/` for `pants package`. Absolute paths, `..` escapes, and trailing slashes are refused. |
| `environment` | `str` | `"__local__"` | Target environment for running the sandboxed PEX. |
| `tags` | `list[str]` | `None` | Arbitrary target tags. |
| `description` | `str \| None` | `None` | Human-readable target description. |

## Output Contract & Validation

- **Output file:** the entry point must write `openapi.json` in its working directory. The exact file name is also provided in the `OPENAPI_OUTPUT` environment variable (`"openapi.json"`).
- **Strict JSON:** `NaN`, `Infinity`, and `-Infinity` are rejected; the file must parse as a UTF-8 JSON object.
- **OpenAPI versions:** **3.0, 3.1, and 3.2** are validated against their official schemas using `openapi-spec-validator`. Missing, non-string, Swagger 2.0, or unknown versions fail with `InvalidOpenApiTarget` naming the offending version.
- **Schema & `$ref` diagnostics:** schema violations report the document path (`paths -> /items -> get -> responses`) and validator reason; unresolved `$ref` pointers name the reference as written (`#/components/...`, `#anchor`, or external URI).
- **Process errors:** nonzero exit codes surface the process's output once inside `ProcessExecutionFailure`; exiting `0` without writing `openapi.json` raises `InvalidOpenApiTarget` carrying any `stdout`/`stderr` once. Runs time out after 600 seconds.
- **Environment isolation:** `PEX_INTERPRETER` and `PEX_SCRIPT` are stripped from `extra_env_vars`, and `PEX_ROOT`, `OPENAPI_OUTPUT`, and `PEX_MODULE` are owned by the plugin.
- **Multi-target limitation:** because every generated snapshot places its file at `openapi.json`, anything that merges two targets whose documents differ fails with Pants' duplicate-file `IntrinsicError` (for example `pants export-codegen ::` across two services, a `python_tests` target depending on both, or an `archive` packaging both). `pants package` is unaffected because each artifact is named after its target.

## Examples

### 1. Separate Export Script (Framework-Agnostic)

Works with FastAPI, Litestar, Flask, Django, or plain Python code without adding build-only code to your production PEX:

```python
# export_openapi.py
import json
import os
from pathlib import Path

from myservice.api import app


def main() -> None:
    output = Path(os.environ.get("OPENAPI_OUTPUT", "openapi.json"))
    output.write_text(json.dumps(app.openapi(), indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
```

```python
# BUILD
openapi_from_pex(
    name="openapi",
    entry_point="export_openapi.py",
    dependencies=[":bin"],
)
```

### 2. Function Entry Point

Point directly at a zero-argument callable in an existing module:

```python
openapi_from_pex(
    name="openapi",
    entry_point="api.py:export_openapi",
    dependencies=[":bin"],
)
```

### 3. Existing CLI Subcommand (No `entry_point` Override)

If your `pex_binary` already has a CLI with an export subcommand (or is a dedicated exporter PEX), omit `entry_point` and pass `args`:

```python
openapi_from_pex(
    name="openapi",
    dependencies=[":bin"],
    args=["export-openapi"],
)
```

### 4. Placeholders via `extra_env_vars`

When constructing the application reads configuration variables, pass non-secret placeholders:

```python
openapi_from_pex(
    name="openapi",
    entry_point="export_openapi.py",
    dependencies=[":bin"],
    extra_env_vars=[
        "APP_ENV=schema",
        "DATABASE_URL=postgresql+asyncpg://u:p@127.0.0.1:1/app",
    ],
)
```

## Plugin Internals

### File Structure

- `contract.py` — Consumer/producer seam (`OUTPUT_FILENAME`, `InvalidOpenApiTarget`, `OpenApiSourcesField`, `OpenApiDocument`, `@union OpenApiSource`, polymorphic `openapi_document`); imports no producer module.
- `target_types.py` — `OpenApiFromPexTarget` (`openapi_from_pex`) and fields (`OpenApiEntryPointField`, `OpenApiArgsField`, `OpenApiExtraEnvVarsField`).
- `rules.py` — Entry-point dependency inference (`InferOpenApiFromPexEntryPointDependency`), sandbox execution with extra-source mounting (`generate_openapi_document`), and `OpenApiSource` producer (`openapi_document`).
- `validation.py` — Lazy `openapi-spec-validator` validation with strict JSON parsing, 3.0/3.1/3.2 version enforcement, and `$ref` diagnostics.
- `package.py` — First consumer (`OpenApiPackageFieldSet`, `package_openapi`), consuming `OpenApiSource` generically via `FieldSetsPerTargetRequest` with zero producer imports.
- `register.py` — Registers `target_types()` and `rules()`.
- `requirements.txt` — Runtime plugin requirements (`openapi-spec-validator>=0.9,<1`, `referencing`), resolved automatically by Pants.

### Consuming the `OpenApiSource` Seam

A downstream consumer (for example, a TypeScript client generator) depends only on `contract.py`:

```python
from pants.engine.environment import EnvironmentName
from pants.engine.internals.graph import find_valid_field_sets
from pants.engine.rules import implicitly
from pants.engine.target import FieldSetsPerTargetRequest

from gusi.pants.backend.openapi.contract import OpenApiSource, openapi_document

sources = await find_valid_field_sets(
    FieldSetsPerTargetRequest(OpenApiSource, targets),
    **implicitly(),
)
document = await openapi_document(
    **implicitly({sources.field_sets[0]: OpenApiSource, environment_name: EnvironmentName})
)
```

`EnvironmentName` must be passed explicitly; omitting it fails Pants' rule-graph check.
