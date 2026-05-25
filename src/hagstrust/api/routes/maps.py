"""Map metadata + radar image streaming for the heatmap UI.

`GET /v1/maps/{map_name}/data` returns the world→pixel transform
{pos_x, pos_y, scale} so the frontend can render world-unit positions
on the radar canvas without baking the constants into JS.

`GET /v1/maps/{map_name}/radar.png` streams the cached awpy radar PNG
from the user's ~/.awpy/maps/ directory. awpy fetches these from
https://awpycs.com on first use; we just forward whatever is on disk.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(prefix="/v1/maps", tags=["maps"])


def _map_data_for(map_name: str) -> dict | None:
    try:
        from awpy.data.map_data import MAP_DATA  # type: ignore
    except ImportError:
        return None
    return MAP_DATA.get(map_name)


def _radar_path(map_name: str) -> Path | None:
    """awpy keeps radar PNGs at ~/.awpy/maps/<map_name>.png."""
    try:
        from awpy.data import MAPS_DIR  # type: ignore

        candidate = Path(MAPS_DIR) / f"{map_name}.png"
        return candidate if candidate.exists() else None
    except ImportError:
        return None


def _ensure_radar(map_name: str) -> Path | None:
    """Try to load the radar from awpy's cache; if missing, ask awpy to
    fetch it from the upstream awpycs.com mirror."""
    found = _radar_path(map_name)
    if found is not None:
        return found
    # awpy 2.x exposes a fetch helper that downloads the maps zip and
    # unpacks it under ~/.awpy/maps/. If that fails, we bail and let
    # the route return 404 — frontend handles the fallback case.
    try:
        from awpy.data import CURRENT_BUILD_ID  # type: ignore
        from awpy.data.utils import fetch_resource  # type: ignore

        fetch_resource("maps", CURRENT_BUILD_ID)
    except Exception:
        return None
    return _radar_path(map_name)


@router.get("/{map_name}/data")
def get_map_data(map_name: str) -> dict:
    data = _map_data_for(map_name)
    if data is None:
        raise HTTPException(
            status_code=404, detail=f"no MAP_DATA for {map_name!r}"
        )
    # Keep only the transform-relevant fields — clients don't need
    # awpy's internal fields, and forwarding the whole dict would
    # leak future-version columns into the API contract.
    return {
        "map_name": map_name,
        "pos_x": float(data.get("pos_x", 0.0)),
        "pos_y": float(data.get("pos_y", 0.0)),
        "scale": float(data.get("scale", 1.0)),
        "rotate": int(data.get("rotate", 0)),
        "zoom": float(data.get("zoom", 1.0)),
    }


@router.get("/{map_name}/radar.png")
def get_map_radar(map_name: str) -> FileResponse:
    path = _ensure_radar(map_name)
    if path is None:
        raise HTTPException(
            status_code=404,
            detail=f"no radar image for {map_name!r}; install/refresh awpy maps",
        )
    return FileResponse(
        path,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )
