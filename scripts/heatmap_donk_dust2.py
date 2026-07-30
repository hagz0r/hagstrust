"""Visual sanity check: plot donk's positions over the de_dust2 radar.

Reads X/Y from awpy ticks for one demo, applies the awpy world->pixel
transform from MAP_DATA, overlays a scatter on the radar image, and saves
a PNG. Used to confirm our spatial features aren't operating on garbage
coordinates.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.image as mpimg
import matplotlib.pyplot as plt
import numpy as np

from awpy import Demo
from awpy.data import MAPS_DIR
from awpy.data.map_data import MAP_DATA


DEMO_PATH = Path(r"C:\Users\hagz0r\Projects\hagstrust\data\benchmark\demos\spirit-vs-falcons-m1-dust2.dem")
OUTPUT_PNG = Path(r"C:\Users\hagz0r\Projects\hagstrust\data\benchmark\heatmap_donk_dust2.png")
DONK_STEAMID = "76561198386265483"
DONK_NAME = "donk"
MAP_NAME = "de_dust2"
DOWNSAMPLE = 10


def main() -> None:
    print(f"Parsing {DEMO_PATH.name} ...")
    demo = Demo(path=DEMO_PATH, verbose=False)
    demo.parse(player_props=["X", "Y", "Z", "health", "team_name"])
    print("Parse OK.")

    ticks = demo.ticks  # polars DataFrame
    print(f"Total tick rows: {ticks.height}")
    print(f"Columns: {ticks.columns}")

    # Filter to donk via steamid (string) OR name fallback.
    # awpy v2 ticks.steamid is int64. Cast to string for compare.
    import polars as pl

    steamid_col = ticks["steamid"]
    if steamid_col.dtype != pl.Utf8:
        steamid_str = steamid_col.cast(pl.Utf8)
        ticks = ticks.with_columns(steamid_str.alias("_steamid_str"))
        donk_mask = pl.col("_steamid_str") == DONK_STEAMID
    else:
        donk_mask = pl.col("steamid") == DONK_STEAMID

    donk_ticks = ticks.filter(donk_mask)
    if donk_ticks.height == 0:
        # Fallback to name
        print("steamid filter found 0 rows; falling back to name match")
        donk_ticks = ticks.filter(pl.col("name") == DONK_NAME)
    print(f"Donk tick rows: {donk_ticks.height}")

    if donk_ticks.height == 0:
        # Diagnostic
        unique_names = ticks["name"].unique().to_list()
        print(f"unique names in demo (first 20): {unique_names[:20]}")
        raise SystemExit("Could not locate donk in tick data")

    # Downsample
    donk_ticks = donk_ticks[::DOWNSAMPLE]
    print(f"After downsample (every {DOWNSAMPLE}th): {donk_ticks.height} rows")

    # Convert to numpy
    xs = donk_ticks["X"].to_numpy().astype(float)
    ys = donk_ticks["Y"].to_numpy().astype(float)
    # awpy v2 ticks expose `side` (CT/TERRORIST), not team_name, even when team_name is requested.
    side_col = None
    for candidate in ("team_name", "side"):
        if candidate in donk_ticks.columns:
            side_col = candidate
            break
    teams = donk_ticks[side_col].to_numpy() if side_col else None
    print(f"Side column used: {side_col}")

    print(f"World X range: [{xs.min():.0f}, {xs.max():.0f}]")
    print(f"World Y range: [{ys.min():.0f}, {ys.max():.0f}]")

    # Apply awpy's transform
    md = MAP_DATA[MAP_NAME]
    pos_x = md["pos_x"]
    pos_y = md["pos_y"]
    scale = md["scale"]
    print(f"MAP_DATA[{MAP_NAME}] = {md}")

    px = (xs - pos_x) / scale
    py = (pos_y - ys) / scale
    print(f"Pixel X range: [{px.min():.0f}, {px.max():.0f}]")
    print(f"Pixel Y range: [{py.min():.0f}, {py.max():.0f}]")

    # Locate radar image
    radar_path = MAPS_DIR / f"{MAP_NAME}.png"
    print(f"Radar image: {radar_path} (exists={radar_path.exists()})")
    if not radar_path.exists():
        raise SystemExit(f"Radar image not found at {radar_path}")

    img = mpimg.imread(str(radar_path))
    print(f"Radar image shape: {img.shape}")

    fig, ax = plt.subplots(figsize=(10, 10), dpi=150)
    ax.imshow(img, zorder=0)
    ax.set_xlim(0, img.shape[1])
    ax.set_ylim(img.shape[0], 0)

    if teams is not None:
        # Tint by side
        ct_mask = np.array([str(t).upper() == "CT" for t in teams])
        t_mask = np.array([str(t).upper() == "TERRORIST" or str(t).upper() == "T" for t in teams])
        ax.scatter(
            px[ct_mask], py[ct_mask],
            c="#3b82f6", s=4, alpha=0.5, label=f"CT ({ct_mask.sum()})", zorder=2,
        )
        ax.scatter(
            px[t_mask], py[t_mask],
            c="#f59e0b", s=4, alpha=0.5, label=f"T ({t_mask.sum()})", zorder=2,
        )
        other_mask = ~(ct_mask | t_mask)
        if other_mask.any():
            ax.scatter(
                px[other_mask], py[other_mask],
                c="#888888", s=3, alpha=0.3, label=f"other ({other_mask.sum()})", zorder=1,
            )
        ax.legend(loc="upper right", fontsize=8)
    else:
        ax.scatter(px, py, c="red", s=4, alpha=0.5, zorder=2)

    ax.set_title(f"donk positions over {MAP_NAME} ({len(px)} points, every {DOWNSAMPLE}th tick)")
    ax.axis("off")

    OUTPUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_PNG, dpi=150, bbox_inches="tight")
    print(f"Saved PNG -> {OUTPUT_PNG}")


if __name__ == "__main__":
    main()
