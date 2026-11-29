# Copyright (c) g-usi contributors.
"""What `python -m pants` does, after installing the g-usi hooks."""

import os
import runpy

from pants_nix import download_cache

cache = os.environ.get("PANTS_NIX_DOWNLOAD_CACHE")
if cache:
    download_cache.install(cache)

if __name__ == "__main__":
    runpy.run_module("pants", run_name="__main__", alter_sys=True)
