import { useEffect, useMemo, useRef, useState } from "react";
import { RefreshCw, ScatterChart } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ErrorState, LoadingCards } from "@/components/ui/states";
import { Skeleton } from "@/components/ui/skeleton";
import { apiClient } from "@/api/client";
import type { AtlasPoint, AtlasResponse, NeighborsResponse } from "@/api/types";
import { useApiResource } from "@/hooks/useApiResource";

const POINT_RADIUS = 3.5;
const HIT_RADIUS = 6;
const SELECTED_RADIUS = 6.5;

export function EmbeddingAtlasPage() {
  const atlas = useApiResource((signal) => apiClient.getMlAtlas(signal), []);

  return (
    <div className="grid gap-6">
      <SummaryRow data={atlas.data} isLoading={atlas.isLoading && atlas.data === null} />

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4">
          <div>
            <CardTitle>UMAP-2D embedding atlas</CardTitle>
            <CardDescription>
              Every dot is one (player, match). Color = player. Click a dot to inspect
              the player's other matches and their top neighbours.
            </CardDescription>
          </div>
          <Button
            disabled={atlas.isLoading}
            onClick={atlas.refetch}
            size="sm"
            type="button"
            variant="outline"
          >
            <RefreshCw className={atlas.isLoading ? "animate-spin" : undefined} />
            Refresh
          </Button>
        </CardHeader>
        <CardContent>
          {atlas.isLoading && atlas.data === null ? (
            <LoadingCards />
          ) : atlas.error ? (
            <ErrorState
              message={atlas.error}
              onRetry={atlas.refetch}
              title="Could not load atlas"
            />
          ) : atlas.data ? (
            <AtlasView data={atlas.data} />
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}

function SummaryRow({
  data,
  isLoading,
}: {
  data: AtlasResponse | null;
  isLoading: boolean;
}) {
  const stats = [
    { label: "Players", value: data?.n_players ?? 0 },
    { label: "Matches", value: data?.n_matches ?? 0 },
    { label: "(player, match) points", value: data?.n_points ?? 0 },
    { label: "Embedding dim", value: data?.embedding_dim ?? 0 },
  ];
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {stats.map((stat) => (
        <Card key={stat.label}>
          <CardContent className="grid gap-2 p-6">
            <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {stat.label}
            </span>
            {isLoading ? (
              <Skeleton className="h-8 w-16" />
            ) : (
              <strong className="text-3xl font-semibold tabular-nums">{stat.value}</strong>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

type Bounds = { minX: number; maxX: number; minY: number; maxY: number };

function computeBounds(points: AtlasPoint[]): Bounds {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const p of points) {
    if (p.x < minX) minX = p.x;
    if (p.x > maxX) maxX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.y > maxY) maxY = p.y;
  }
  const pad = 0.04;
  const w = maxX - minX || 1;
  const h = maxY - minY || 1;
  return {
    minX: minX - w * pad,
    maxX: maxX + w * pad,
    minY: minY - h * pad,
    maxY: maxY + h * pad,
  };
}

function hashSteamId(steamid: string): number {
  // Cheap deterministic hash → [0, 1) — used for hue.
  let h = 0;
  for (let i = 0; i < steamid.length; i += 1) {
    h = (h * 31 + steamid.charCodeAt(i)) >>> 0;
  }
  return (h % 360) / 360;
}

function colorFor(steamid: string, dimmed: boolean): string {
  const hue = hashSteamId(steamid) * 360;
  const sat = dimmed ? 18 : 78;
  const light = dimmed ? 45 : 60;
  return `hsl(${hue.toFixed(0)} ${sat}% ${light}%)`;
}

function AtlasView({ data }: { data: AtlasResponse }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [size, setSize] = useState({ w: 800, h: 560 });
  const [hover, setHover] = useState<AtlasPoint | null>(null);
  const [selected, setSelected] = useState<AtlasPoint | null>(null);
  const [neighbors, setNeighbors] = useState<NeighborsResponse | null>(null);
  const [neighborsLoading, setNeighborsLoading] = useState(false);
  const [neighborsError, setNeighborsError] = useState<string | null>(null);

  const points = data.points;
  const bounds = useMemo(() => computeBounds(points), [points]);

  // Same-player indices for the current selection (faster than scanning each draw).
  const selectedSameplayer = useMemo(() => {
    if (!selected) return new Set<number>();
    const out = new Set<number>();
    points.forEach((p, i) => {
      if (p.steamid === selected.steamid) out.add(i);
    });
    return out;
  }, [points, selected]);

  // Hit indices from the latest neighbour query.
  const neighborIndex = useMemo(() => {
    if (!neighbors) return new Map<string, { rank: number; isHit: boolean }>();
    const m = new Map<string, { rank: number; isHit: boolean }>();
    neighbors.neighbors.forEach((n, i) => {
      m.set(`${n.steamid}|${n.match_id}`, { rank: i + 1, isHit: n.is_hit });
    });
    return m;
  }, [neighbors]);

  // Project a point to canvas px.
  const projection = useMemo(() => {
    const padX = 20;
    const padY = 20;
    const w = size.w - padX * 2;
    const h = size.h - padY * 2;
    return (p: AtlasPoint) => {
      const px = padX + ((p.x - bounds.minX) / (bounds.maxX - bounds.minX)) * w;
      const py = padY + ((p.y - bounds.minY) / (bounds.maxY - bounds.minY)) * h;
      return { px, py };
    };
  }, [bounds, size]);

  // Resize observer: keep canvas matching its container.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const parent = canvas.parentElement;
    if (!parent) return;
    const ro = new ResizeObserver((entries) => {
      for (const e of entries) {
        const { width } = e.contentRect;
        const w = Math.max(320, Math.floor(width));
        const h = Math.max(360, Math.floor((w * 9) / 16));
        setSize({ w, h });
      }
    });
    ro.observe(parent);
    return () => ro.disconnect();
  }, []);

  // Re-draw whenever inputs change.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = size.w * dpr;
    canvas.height = size.h * dpr;
    canvas.style.width = `${size.w}px`;
    canvas.style.height = `${size.h}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Background.
    ctx.fillStyle = "rgba(255,255,255,0.02)";
    ctx.fillRect(0, 0, size.w, size.h);

    // Two passes: dimmed points first (when something is selected), highlighted second.
    const hasSelection = selected !== null;
    points.forEach((p, i) => {
      const sameAsSelected = selectedSameplayer.has(i);
      const isSelected = selected
        ? p.steamid === selected.steamid && p.match_id === selected.match_id
        : false;
      const neighbourMeta = neighborIndex.get(`${p.steamid}|${p.match_id}`);
      const isHover =
        hover !== null && hover.steamid === p.steamid && hover.match_id === p.match_id;
      const dimmed = hasSelection && !sameAsSelected && !neighbourMeta;

      const { px, py } = projection(p);
      ctx.beginPath();
      let radius = POINT_RADIUS;
      if (neighbourMeta) radius = HIT_RADIUS;
      if (isSelected) radius = SELECTED_RADIUS + 1;
      if (isHover) radius = SELECTED_RADIUS;
      ctx.arc(px, py, radius, 0, Math.PI * 2);
      ctx.fillStyle = colorFor(p.steamid, dimmed);
      ctx.globalAlpha = dimmed ? 0.35 : 0.95;
      ctx.fill();

      if (neighbourMeta) {
        ctx.lineWidth = 2;
        ctx.strokeStyle = neighbourMeta.isHit
          ? "rgba(52,211,153,0.95)" // emerald — hit
          : "rgba(248,113,113,0.95)"; // red — miss
        ctx.stroke();
      } else if (isSelected) {
        ctx.lineWidth = 2.5;
        ctx.strokeStyle = "rgba(255,255,255,0.85)";
        ctx.stroke();
      } else if (sameAsSelected) {
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = "rgba(255,255,255,0.65)";
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    });

    // Connect same-player points with light lines.
    if (selected && selectedSameplayer.size > 1) {
      ctx.strokeStyle = "rgba(255,255,255,0.18)";
      ctx.lineWidth = 1;
      const positions: { px: number; py: number }[] = [];
      selectedSameplayer.forEach((i) => positions.push(projection(points[i])));
      // Star pattern from selection to siblings.
      const root = projection(selected);
      ctx.beginPath();
      for (const pos of positions) {
        ctx.moveTo(root.px, root.py);
        ctx.lineTo(pos.px, pos.py);
      }
      ctx.stroke();
    }
  }, [points, projection, size, hover, selected, selectedSameplayer, neighborIndex]);

  // Hit-test on mouse move.
  const findNearest = (clientX: number, clientY: number): AtlasPoint | null => {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const cx = clientX - rect.left;
    const cy = clientY - rect.top;
    let best: { dist2: number; p: AtlasPoint } | null = null;
    for (const p of points) {
      const { px, py } = projection(p);
      const dx = px - cx;
      const dy = py - cy;
      const d2 = dx * dx + dy * dy;
      if (d2 > 9 * 9) continue; // 9-px tolerance
      if (!best || d2 < best.dist2) best = { dist2: d2, p };
    }
    return best ? best.p : null;
  };

  // Fetch neighbours whenever selection changes.
  useEffect(() => {
    if (!selected) {
      setNeighbors(null);
      setNeighborsError(null);
      return;
    }
    const controller = new AbortController();
    setNeighborsLoading(true);
    setNeighborsError(null);
    apiClient
      .getMlNeighbors(
        { steamid: selected.steamid, match_id: selected.match_id, k: 10 },
        controller.signal,
      )
      .then((res) => {
        if (controller.signal.aborted) return;
        setNeighbors(res);
      })
      .catch((cause) => {
        if (controller.signal.aborted) return;
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setNeighborsError(String(cause?.message ?? cause));
      })
      .finally(() => {
        if (controller.signal.aborted) return;
        setNeighborsLoading(false);
      });
    return () => controller.abort();
  }, [selected]);

  return (
    <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
      <div className="relative overflow-hidden rounded-md border border-border bg-muted/40">
        <canvas
          ref={canvasRef}
          className="block w-full cursor-crosshair"
          onMouseMove={(e) => setHover(findNearest(e.clientX, e.clientY))}
          onMouseLeave={() => setHover(null)}
          onClick={(e) => {
            const p = findNearest(e.clientX, e.clientY);
            if (p) setSelected(p);
          }}
        />
        {hover && !selected ? (
          <HoverChip point={hover} />
        ) : null}
      </div>
      <div className="grid gap-4">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Selection</CardTitle>
            <CardDescription>
              {selected
                ? "Click a different point to switch player."
                : "Click any point in the atlas to inspect that player."}
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 text-sm">
            {!selected ? (
              <p className="text-muted-foreground">No selection yet.</p>
            ) : (
              <>
                <SelectionRow label="Steam ID" value={selected.steamid} />
                <SelectionRow label="Match" value={selected.match_id} />
                <SelectionRow
                  label="Round-segments pooled"
                  value={String(selected.n_segments)}
                />
                <div className="flex items-center gap-2 pt-1">
                  <span
                    className="inline-block size-3 rounded-full"
                    style={{ background: colorFor(selected.steamid, false) }}
                  />
                  <span className="text-muted-foreground">player colour</span>
                </div>
                <Button
                  className="justify-self-start"
                  onClick={() => setSelected(null)}
                  size="sm"
                  type="button"
                  variant="outline"
                >
                  Clear selection
                </Button>
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Top-10 nearest</CardTitle>
            <CardDescription>
              Green = same player different match (hit). Red = different player (miss).
            </CardDescription>
          </CardHeader>
          <CardContent className="text-sm">
            {!selected ? (
              <p className="text-muted-foreground">Select a point to see neighbours.</p>
            ) : neighborsLoading ? (
              <Skeleton className="h-32 w-full" />
            ) : neighborsError ? (
              <p className="text-red-400">{neighborsError}</p>
            ) : neighbors ? (
              <ol className="grid gap-2">
                {neighbors.neighbors.map((n, i) => (
                  <li
                    className="flex items-center gap-3 rounded-md border border-border bg-muted/30 px-3 py-2"
                    key={`${n.steamid}-${n.match_id}-${i}`}
                  >
                    <span className="w-5 text-right font-mono text-xs text-muted-foreground">
                      {i + 1}
                    </span>
                    <Badge variant={n.is_hit ? "success" : "destructive"}>
                      {n.is_hit ? "hit" : "miss"}
                    </Badge>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs text-foreground">
                        {n.match_id}
                      </div>
                      <div className="font-mono text-[10px] text-muted-foreground">
                        sid {n.steamid.slice(-8)}
                      </div>
                    </div>
                    <span className="text-right font-mono text-xs tabular-nums">
                      {n.similarity.toFixed(3)}
                    </span>
                  </li>
                ))}
                <li className="pt-1 text-xs text-muted-foreground">
                  Same-player matches in atlas:{" "}
                  <strong className="font-mono tabular-nums">
                    {neighbors.same_player_in_atlas}
                  </strong>
                </li>
              </ol>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Legend</CardTitle>
            <CardDescription>
              <ScatterChart className="inline size-3 align-text-bottom" /> UMAP cosine
              projection of mouse-only encoder (4 channels, magnitude-removed eval).
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-2 text-sm">
            <LegendItem
              color="rgba(52,211,153,0.95)"
              label="Top-10 neighbour, same player (hit)"
            />
            <LegendItem
              color="rgba(248,113,113,0.95)"
              label="Top-10 neighbour, different player (miss)"
            />
            <LegendItem
              color="rgba(255,255,255,0.85)"
              label="Selected (player, match)"
            />
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function HoverChip({ point }: { point: AtlasPoint }) {
  return (
    <div className="pointer-events-none absolute left-3 top-3 max-w-[80%] rounded-md border border-border bg-background/95 px-3 py-2 text-xs shadow-md">
      <div className="truncate font-mono text-foreground">{point.match_id}</div>
      <div className="font-mono text-muted-foreground">
        sid {point.steamid.slice(-10)}
      </div>
      <div className="text-muted-foreground">
        {point.n_segments} round-segments
      </div>
    </div>
  );
}

function SelectionRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid gap-0.5">
      <span className="text-xs uppercase tracking-wide text-muted-foreground">
        {label}
      </span>
      <code className="break-all rounded-md bg-muted px-2 py-1 text-[11px]">
        {value}
      </code>
    </div>
  );
}

function LegendItem({ color, label }: { color: string; label: string }) {
  return (
    <div className="flex items-center gap-2">
      <span
        className="inline-block size-3 rounded-full ring-2"
        style={{ background: color, boxShadow: `0 0 0 1px ${color}` }}
      />
      <span className="text-muted-foreground">{label}</span>
    </div>
  );
}
