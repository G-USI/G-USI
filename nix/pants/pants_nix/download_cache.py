# Copyright (c) g-usi contributors.
"""Offline download cache for Pants' external tool downloads.

Pants fetches external tools (rustup-init, node, ...) through `DownloadFile` and
memoizes them in its LMDB store, which cannot be shipped between machines or
recreated without network access. This module lets a plain directory stand in
for that store: one file per download, named by its sha256.

    <cache>/<sha256>/<file name>

  - present: the request's URL is rewritten to file://, and Pants' native
    download path reads the file locally, still checking the expected digest.
  - absent: Pants downloads as usual and the bytes are saved there, so one
    online warm-up run fills the cache for later offline runs.

The original file name is kept because Pants names a downloaded file after the
last segment of its URL.

Activated by `pants_nix/__main__.py` when PANTS_NIX_DOWNLOAD_CACHE is set.
"""

import hashlib
import importlib
import importlib.machinery
import importlib.util
import os
import sys
from urllib.parse import urlparse

_TARGET = "pants.engine.internals.native_engine"


def install(cache):
    """Patch `native_engine.download_file` as soon as Pants imports it."""
    sys.meta_path.insert(0, _Finder(cache))


async def _record(get_digest_contents, digest, fingerprint, local):
    """Save a freshly downloaded file under its sha256, if it is not there yet."""
    try:
        for file_content in await get_digest_contents(digest):
            data = file_content.content
            if hashlib.sha256(data).hexdigest() != fingerprint:
                continue
            os.makedirs(os.path.dirname(local), exist_ok=True)
            tmp = f"{local}.{os.getpid()}.tmp"
            with open(tmp, "wb") as fp:
                fp.write(data)
            os.replace(tmp, local)
            return
    except OSError as e:
        # A read-only cache (an offline build) cannot record; the download worked.
        print(f"pants_nix: not recording {fingerprint}: {e}", file=sys.stderr)


def _install(native_engine, cache):
    download_file = native_engine.download_file
    get_digest_contents = native_engine.get_digest_contents

    async def cached_download_file(request):
        fingerprint = request.expected_digest.fingerprint
        local = os.path.join(cache, fingerprint, os.path.basename(urlparse(request.url).path))
        if os.path.isfile(local):
            with open(local, "rb") as fp:
                if hashlib.sha256(fp.read()).hexdigest() != fingerprint:
                    raise ValueError(f"PANTS_NIX_DOWNLOAD_CACHE: {local} does not match its name")
            # NativeDownloadFile's __init__ parameters do not all match its field
            # names, so dataclasses.replace() cannot be used here.
            object.__setattr__(request, "url", f"file://{local}")
            return await download_file(request)
        digest = await download_file(request)
        await _record(get_digest_contents, digest, fingerprint, local)
        return digest

    native_engine.download_file = cached_download_file


class _PatchingLoader:
    """Runs the real loader, then patches the module it loaded."""

    def __init__(self, wrapped, cache):
        self._wrapped = wrapped
        self._cache = cache

    def create_module(self, spec):
        return self._wrapped.create_module(spec)

    def exec_module(self, module):
        self._wrapped.exec_module(module)
        _install(module, self._cache)

    def __getattr__(self, name):
        return getattr(self._wrapped, name)


class _LoadedLoader:
    """Lets an import complete with a module that was loaded meanwhile."""

    def __init__(self, module):
        self._module = module

    def create_module(self, spec):
        return self._module

    def exec_module(self, module):
        pass


class _Finder:
    def __init__(self, cache):
        self._cache = cache
        self._busy = False

    def find_spec(self, fullname, path=None, target=None):
        if fullname != _TARGET or self._busy:
            return None
        self._busy = True
        try:
            spec = importlib.util.find_spec(fullname)
        finally:
            self._busy = False
        if spec is None or spec.loader is None:
            return None
        if fullname in sys.modules:
            # Imported while we looked it up (by a parent package): patch in place.
            _install(sys.modules[fullname], self._cache)
            return importlib.machinery.ModuleSpec(fullname, _LoadedLoader(sys.modules[fullname]))
        spec.loader = _PatchingLoader(spec.loader, self._cache)
        return spec
