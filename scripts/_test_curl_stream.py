"""Smoke test: can we stream-download an HLTV demo via curl_cffi?"""
from __future__ import annotations

import asyncio
import sys


async def main() -> None:
    from curl_cffi.requests import AsyncSession

    url = "https://www.hltv.org/download/demo/102967"
    print(f"GET {url}", flush=True)
    async with AsyncSession() as s:
        # Try stream=True, follow redirects; only read a few KB then abort.
        r = await s.get(url, impersonate="chrome124", timeout=60, stream=True)
        print("status:", r.status_code, flush=True)
        print("final url:", r.url, flush=True)
        print("content-length:", r.headers.get("content-length"), flush=True)
        print("content-type:", r.headers.get("content-type"), flush=True)
        bytes_read = 0
        async for chunk in r.aiter_content(chunk_size=1024 * 1024):
            bytes_read += len(chunk)
            if bytes_read >= 2 * 1024 * 1024:  # ~2 MiB is enough proof
                break
        print(f"read {bytes_read} bytes from stream", flush=True)
        await r.aclose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as err:
        print(f"FAIL: {type(err).__name__}: {err}", flush=True)
        sys.exit(1)
