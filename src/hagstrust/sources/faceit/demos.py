"""Download + decompress a FACEIT demo URL into a raw .dem on disk.

FACEIT serves demos as `.dem.zst` from Backblaze (https://demos-*.backblaze.faceit-cdn.net/).
The URLs are NOT signed - any client can GET them with no auth.
We stream the .zst body, pipe through zstandard decompression, and write
the decompressed .dem to the destination path atomically.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import httpx
import zstandard as zstd

log = logging.getLogger(__name__)

# Generous timeout because demos can be 100-300 MB and Backblaze isn't always fast.
DOWNLOAD_TIMEOUT = httpx.Timeout(60.0, connect=10.0)
CHUNK_BYTES = 1024 * 256  # 256 KB read chunks


def download_demo(url: str, dest: Path, *, overwrite: bool = False) -> dict:
    """Download `url` (.dem.zst) to `dest` (.dem). Returns metadata dict.

    Idempotent: if `dest` exists and not `overwrite`, returns the existing
    file's metadata without re-downloading. Atomic via tmp + rename.

    Returns: {"dest": Path, "bytes": int, "sha256": str, "skipped": bool}
    """
    dest = Path(dest)
    if dest.exists() and not overwrite and dest.stat().st_size > 0:
        sha = _sha256(dest)
        return {
            "dest": dest,
            "bytes": dest.stat().st_size,
            "sha256": sha,
            "skipped": True,
        }

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")

    dctx = zstd.ZstdDecompressor()

    # Stream-decompress straight to disk - never hold the whole .dem in memory.
    with httpx.stream("GET", url, timeout=DOWNLOAD_TIMEOUT, follow_redirects=True) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fh, dctx.stream_writer(fh, closefd=False) as decompressor:
            for chunk in resp.iter_bytes(CHUNK_BYTES):
                decompressor.write(chunk)

    # Hash + size of the decompressed result in a second streaming pass.
    sha = _sha256(tmp)
    total = tmp.stat().st_size
    tmp.replace(dest)

    return {
        "dest": dest,
        "bytes": total,
        "sha256": sha,
        "skipped": False,
    }


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
