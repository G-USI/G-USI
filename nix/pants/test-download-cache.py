# Copyright (c) g-usi contributors.
"""Exercised by the flake check `pants-nix-download-cache`.

Runs download_cache against a stub `pants.engine.internals.native_engine`, so
it needs the pants_nix package but not Pants itself."""

import asyncio
import hashlib
import os
import sys
import tempfile

PAYLOAD = b"#!/bin/sh\necho a downloaded tool\n"

STUB = '''
class FileContent:
    def __init__(self, path, content, is_executable):
        self.path, self.content, self.is_executable = path, content, is_executable


URLS = []


async def download_file(request):
    URLS.append(request.url)
    return "digest"


async def get_digest_contents(digest):
    return [FileContent("tool", PAYLOAD, True)]
'''


class Digest:
    def __init__(self, fingerprint):
        self.fingerprint = fingerprint


class Request:
    def __init__(self, url, fingerprint):
        self.url = url
        self.expected_digest = Digest(fingerprint)


def write_stub():
    """A fake native_engine, imported by the hook through the normal machinery."""
    root = tempfile.mkdtemp()
    package = os.path.join(root, "pants", "engine", "internals")
    os.makedirs(package)
    for parent in ("pants", "pants/engine"):
        open(os.path.join(root, parent, "__init__.py"), "w").close()
    source = f"PAYLOAD = {PAYLOAD!r}\n" + STUB
    with open(os.path.join(package, "native_engine.py"), "w") as fp:
        fp.write(source)
    with open(os.path.join(package, "__init__.py"), "w") as fp:
        fp.write(f"PAYLOAD = {PAYLOAD!r}\n")
    sys.path.insert(0, root)
    return root


def expect(condition, message):
    if not condition:
        raise SystemExit(f"FAIL: {message}")


def main():
    root = write_stub()
    cache = os.path.join(root, "cache")
    os.makedirs(cache)

    from pants_nix import download_cache

    download_cache.install(cache)

    import pants.engine.internals.native_engine as native_engine
    from pants.engine.internals import PAYLOAD

    expect(
        native_engine.download_file.__qualname__ == "_install.<locals>.cached_download_file",
        "the hook was not installed on native_engine.download_file",
    )

    fingerprint = hashlib.sha256(PAYLOAD).hexdigest()
    url = "https://example.invalid/dist/tool"
    recorded = os.path.join(cache, fingerprint, "tool")
    download = native_engine.download_file

    # A miss downloads and records the file under its hash and original name.
    expect(asyncio.run(download(Request(url, fingerprint))) == "digest", "miss lost the digest")
    expect(native_engine.URLS == [url], f"miss did not download exactly once: {native_engine.URLS}")
    with open(recorded, "rb") as fp:
        expect(fp.read() == PAYLOAD, "miss did not record the payload")

    # A hit is served through file://, without downloading.
    expect(asyncio.run(download(Request(url, fingerprint))) == "digest", "hit lost the digest")
    expect(
        native_engine.URLS == [url, f"file://{recorded}"],
        f"hit was not rewritten to file://: {native_engine.URLS}",
    )

    # A corrupted cache entry is refused, not served.
    with open(recorded, "wb") as fp:
        fp.write(b"corrupted")
    try:
        asyncio.run(download(Request(url, fingerprint)))
    except ValueError:
        pass
    else:
        raise SystemExit("FAIL: a corrupted cache entry was accepted")

    print("pants_nix.download_cache: record, serve and refuse all behave")


main()
