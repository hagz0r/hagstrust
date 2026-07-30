"""Server-side download + extract for analyze-from-urls flow.

Fetches a remote archive (typically an HLTV /download/demo/<id> link),
streams it to disk, and unpacks it into one or more .dem files in the
target directory. Supports plain .dem, .dem.gz, .zip and .rar archives;
.rar is delegated to the `7z` binary (HLTV uses .rar for pro demos).

HTTP is performed via curl_cffi with Chrome TLS impersonation so that
Cloudflare-protected hosts like hltv.org and r2-demos.hltv.org let the
request through. Regular httpx is blocked at 403 by the WAF.
"""

from __future__ import annotations

import asyncio
import gzip
import logging
import re
import shutil
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import unquote, urlparse

from curl_cffi.requests import AsyncSession

LOGGER = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 1024  # 1 MiB
DOWNLOAD_TIMEOUT_SECONDS = 60 * 30  # 30 min per artifact
BROWSER_IMPERSONATE = "chrome124"

# Bytes-progress callback: (url, bytes_loaded, bytes_total_or_None).
BytesProgress = Callable[[str, int, int | None], Awaitable[None] | None]


@dataclass(frozen=True)
class DownloadedDemo:
    """One extracted .dem file produced from a remote URL."""

    source_url: str
    archive_filename: str
    demo_path: Path


class UrlDownloadError(RuntimeError):
    """Raised when a URL cannot be downloaded or unpacked into a .dem."""


_FILENAME_HEADER_RE = re.compile(r'filename\*?=(?:UTF-8\'\')?"?([^";\r\n]+)"?', re.IGNORECASE)


def _filename_from_response(response, fallback_url: str) -> str:
    """Extract a sane archive filename from response headers or URL path."""
    disposition = response.headers.get("content-disposition")
    if disposition:
        match = _FILENAME_HEADER_RE.search(disposition)
        if match:
            name = unquote(match.group(1).strip())
            if name:
                return _sanitize(name)
    final_url = str(getattr(response, "url", "") or fallback_url)
    parsed = urlparse(final_url)
    if parsed.path:
        candidate = unquote(Path(parsed.path).name)
        if candidate:
            return _sanitize(candidate)
    return f"download-{uuid.uuid4().hex[:8]}.bin"


def _sanitize(name: str) -> str:
    """Strip path separators and other unfriendly chars from a filename."""
    cleaned = name.replace("\\", "/").split("/")[-1]
    # Allow alnum, dot, dash, underscore; drop everything else.
    safe = re.sub(r"[^A-Za-z0-9._\-]", "_", cleaned).strip("._")
    return safe or f"download-{uuid.uuid4().hex[:8]}.bin"


async def _stream_to_file(
    session: AsyncSession,
    url: str,
    target_dir: Path,
    on_bytes: BytesProgress | None,
) -> Path:
    """Stream `url` to a file in `target_dir`; return the saved path."""
    target_dir.mkdir(parents=True, exist_ok=True)
    response = await session.get(
        url,
        impersonate=BROWSER_IMPERSONATE,
        timeout=DOWNLOAD_TIMEOUT_SECONDS,
        stream=True,
        allow_redirects=True,
    )
    try:
        if response.status_code >= 400:
            raise UrlDownloadError(
                f"GET {url} returned HTTP {response.status_code}"
            )
        filename = _filename_from_response(response, url)
        target = target_dir / filename
        if target.exists():
            target = target_dir / f"{uuid.uuid4().hex[:8]}-{filename}"
        total_raw = response.headers.get("content-length")
        total = int(total_raw) if total_raw and str(total_raw).isdigit() else None
        loaded = 0
        with target.open("wb") as fp:
            async for chunk in response.aiter_content(chunk_size=CHUNK_SIZE):
                if not chunk:
                    continue
                fp.write(chunk)
                loaded += len(chunk)
                if on_bytes is not None:
                    result = on_bytes(url, loaded, total)
                    if asyncio.iscoroutine(result):
                        await result
        return target
    finally:
        await response.aclose()


def _extract_archive(archive_path: Path, target_dir: Path) -> list[Path]:
    """Return list of .dem files extracted from `archive_path`.

    For .dem (no compression) the file is simply moved into target_dir.
    """
    suffixes = [s.lower() for s in archive_path.suffixes]
    if suffixes and suffixes[-1] == ".dem":
        destination = target_dir / archive_path.name
        if destination != archive_path:
            shutil.move(str(archive_path), destination)
        return [destination]

    if (
        len(suffixes) >= 2
        and suffixes[-1] == ".gz"
        and suffixes[-2] == ".dem"
    ):
        return [_extract_gz(archive_path, target_dir)]

    if suffixes and suffixes[-1] == ".gz":
        # Generic .gz wrapping a .dem (no .dem.gz double suffix).
        return [_extract_gz(archive_path, target_dir, force_dem_suffix=True)]

    if suffixes and suffixes[-1] == ".zip":
        return _extract_zip(archive_path, target_dir)

    if suffixes and suffixes[-1] == ".rar":
        return _extract_rar(archive_path, target_dir)

    raise UrlDownloadError(
        f"unsupported archive: {archive_path.name} "
        f"(expected .dem / .dem.gz / .zip / .rar)"
    )


def _extract_gz(archive_path: Path, target_dir: Path, force_dem_suffix: bool = False) -> Path:
    output_name = archive_path.name[:-3]
    if force_dem_suffix and not output_name.lower().endswith(".dem"):
        output_name += ".dem"
    output_path = target_dir / output_name
    with gzip.open(archive_path, "rb") as src, output_path.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    archive_path.unlink(missing_ok=True)
    return output_path


def _extract_zip(archive_path: Path, target_dir: Path) -> list[Path]:
    extracted: list[Path] = []
    with zipfile.ZipFile(archive_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            member = Path(info.filename).name
            lower = member.lower()
            if lower.endswith(".dem"):
                target = target_dir / member
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                extracted.append(target)
            elif lower.endswith(".dem.gz"):
                target = target_dir / member[:-3]
                with zf.open(info, "r") as src:
                    with gzip.GzipFile(fileobj=src) as gz, target.open("wb") as dst:
                        shutil.copyfileobj(gz, dst)
                extracted.append(target)
    archive_path.unlink(missing_ok=True)
    if not extracted:
        raise UrlDownloadError(f"no .dem entries inside {archive_path.name}")
    return extracted


def _extract_rar(archive_path: Path, target_dir: Path) -> list[Path]:
    """Extract .rar via the `7z` binary, which Windows usually has via scoop/choco."""
    binary = shutil.which("7z") or shutil.which("7z.exe")
    if not binary:
        raise UrlDownloadError(
            f"cannot extract {archive_path.name}: 7z binary not found on PATH"
        )
    before = {p.resolve() for p in target_dir.iterdir() if p.is_file()}
    # `e` extracts without directories, `-y` accepts prompts, `-o` sets output dir.
    proc = __import__("subprocess").run(
        [binary, "e", str(archive_path), f"-o{target_dir}", "-y", "-bd"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise UrlDownloadError(
            f"7z failed on {archive_path.name}: {proc.stderr.strip() or proc.stdout.strip()}"
        )
    after = {p.resolve() for p in target_dir.iterdir() if p.is_file()}
    new_files = [p for p in after - before if p.suffix.lower() == ".dem"]
    archive_path.unlink(missing_ok=True)
    if not new_files:
        raise UrlDownloadError(f"no .dem entries inside {archive_path.name}")
    return new_files


async def download_and_extract(
    url: str,
    target_dir: Path,
    *,
    session: AsyncSession | None = None,
    on_bytes: BytesProgress | None = None,
) -> list[DownloadedDemo]:
    """Download `url` and return list of extracted .dem files in `target_dir`.

    If `session` is provided, the caller owns its lifecycle. Otherwise a new
    `curl_cffi` AsyncSession is created. Chrome TLS impersonation is applied
    to every request so Cloudflare WAF lets the traffic through.
    """
    owns_session = session is None
    if session is None:
        session = AsyncSession()
    try:
        archive_path = await _stream_to_file(session, url, target_dir, on_bytes)
    finally:
        if owns_session:
            await session.close()

    archive_filename = archive_path.name
    try:
        demo_paths = await asyncio.to_thread(_extract_archive, archive_path, target_dir)
    except UrlDownloadError:
        raise
    except Exception as err:
        raise UrlDownloadError(
            f"extraction failed for {archive_filename}: {err}"
        ) from err

    return [
        DownloadedDemo(source_url=url, archive_filename=archive_filename, demo_path=p)
        for p in demo_paths
    ]
