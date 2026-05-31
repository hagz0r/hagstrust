import { useEffect, useMemo, useRef, useState } from "react";
import { RefreshCw, ScatterChart, Search, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ErrorState, LoadingCards } from "@/components/ui/states";
import { Skeleton } from "@/components/ui/skeleton";
import { apiClient } from "@/api/client";
import type { AtlasPoint, AtlasResponse, NeighborsResponse } from "@/api/types";
import { useApiResource } from "@/hooks/useApiResource";

const POINT_RADIUS = 3.5;
const HIT_RADIUS = 6;
const SELECTED_RADIUS = 6.5;

type AppliedFilter = {
  player?: string | null; // steamid filter
  map?: string | null;
  matchup?: string | null;
};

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
              {atlas.data?.n_points ?? 0} dots — one per (player, match). Color = player.
              Click a dot to inspect the player's other matches and their top-10 neighbours;
              search or filter to narrow what's visible.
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

function displayName(p: { nickname?: string | null; steamid: string }): string {
  return p.nickname && p.nickname.length > 0 ? p.nickname : `sid ${p.steamid.slice(-10)}`;
}

function AtlasView({ data }: { data: AtlasResponse }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [size, setSize] = useState({ w: 800, h: 560 });
  const [hover, setHover] = useState<AtlasPoint | null>(null);
  const [selected, setSelected] = useState<AtlasPoint | null>(null);
  const [neighbors, setNeighbors] = useState<NeighborsResponse | null>(null);
  const [neighborsLoading, setNeighborsLoading] = useState(false);
  const [neighborsError, setNeighborsError] = useState<string | null>(null);

  // Filters
  const [searchTerm, setSearchTerm] = useState("");
  const [filter, setFilter] = useState<AppliedFilter>({});

  const points = data.points;

  // Available maps + matchups, sorted by popularity.
  const mapsByCount = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const p of points) if (p.map) counts[p.map] = (counts[p.map] ?? 0) + 1;
    return Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([m]) => m);
  }, [points]);

  // Apply filters/search to derive the "active" subset (still drawn,
  // others get dimmed instead of dropped — visual context matters).
  const activeMask = useMemo(() => {
    const term = searchTerm.trim().toLowerCase();
    const out = new Array<boolean>(points.length);
    for (let i = 0; i < points.length; i += 1) {
      const p = points[i];
      let ok = true;
      if (filter.map && p.map !== filter.map) ok = false;
      if (ok && filter.matchup && p.matchup !== filter.matchup) ok = false;
      if (ok && filter.player && p.steamid !== filter.player) ok = false;
      if (ok && term) {
        const nick = (p.nickname ?? "").toLowerCase();
        const sid = p.steamid.toLowerCase();
        const m = (p.match_id ?? "").toLowerCase();
        if (!(nick.includes(term) || sid.includes(term) || m.includes(term))) {
          ok = false;
        }
      }
      out[i] = ok;
    }
    return out;
  }, [points, filter, searchTerm]);

  const activeCount = useMemo(
    () => activeMask.reduce((acc, v) => acc + (v ? 1 : 0), 0),
    [activeMask],
  );

  const bounds = useMemo(() => computeBounds(points), [points]);

  const selectedSameplayer = useMemo(() => {
    if (!selected) return new Set<number>();
    const out = new Set<number>();
    points.forEach((p, i) => {
      if (p.steamid === selected.steamid) out.add(i);
    });
    return out;
  }, [points, selected]);

  const neighborIndex = useMemo(() => {
    if (!neighbors) return new Map<string, { rank: number; isHit: boolean }>();
    const m = new Map<string, { rank: number; isHit: boolean }>();
    neighbors.neighbors.forEach((n, i) => {
      m.set(`${n.steamid}|${n.match_id}`, { rank: i + 1, isHit: n.is_hit });
    });
    return m;
  }, [neighbors]);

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

    ctx.fillStyle = "rgba(255,255,255,0.02)";
    ctx.fillRect(0, 0, size.w, size.h);

    const hasSelection = selected !== null;

    // Two-pass: inactive (dim) first, then active on top.
    const drawPoint = (p: AtlasPoint, i: number, active: boolean) => {
      const sameAsSelected = selectedSameplayer.has(i);
      const isSelected = selected
        ? p.steamid === selected.steamid && p.match_id === selected.match_id
        : false;
      const neighbourMeta = neighborIndex.get(`${p.steamid}|${p.match_id}`);
      const isHover =
        hover !== null && hover.steamid === p.steamid && hover.match_id === p.match_id;

      // dimmed if filter doesn't include this point, OR a selection exists and
      // this isn't part of the selected player / not a neighbour.
      const dimmedByFilter = !active;
      const dimmedBySelection =
        hasSelection && !sameAsSelected && !neighbourMeta;
      const dimmed = dimmedByFilter || dimmedBySelection;

      const { px, py } = projection(p);
      ctx.beginPath();
      let radius = POINT_RADIUS;
      if (neighbourMeta) radius = HIT_RADIUS;
      if (isSelected) radius = SELECTED_RADIUS + 1;
      if (isHover) radius = SELECTED_RADIUS;
      ctx.arc(px, py, radius, 0, Math.PI * 2);
      ctx.fillStyle = colorFor(p.steamid, dimmed);
      ctx.globalAlpha = dimmed ? 0.25 : 0.95;
      ctx.fill();

      if (neighbourMeta) {
        ctx.lineWidth = 2;
        ctx.strokeStyle = neighbourMeta.isHit
          ? "rgba(52,211,153,0.95)"
          : "rgba(248,113,113,0.95)";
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
    };

    // Pass 1: inactive points (dim).
    points.forEach((p, i) => {
      if (!activeMask[i]) drawPoint(p, i, false);
    });
    // Pass 2: active.
    points.forEach((p, i) => {
      if (activeMask[i]) drawPoint(p, i, true);
    });

    // Same-player star.
    if (selected && selectedSameplayer.size > 1) {
      ctx.strokeStyle = "rgba(255,255,255,0.18)";
      ctx.lineWidth = 1;
      const root = projection(selected);
      ctx.beginPath();
      selectedSameplayer.forEach((i) => {
        const pos = projection(points[i]);
        ctx.moveTo(root.px, root.py);
        ctx.lineTo(pos.px, pos.py);
      });
      ctx.stroke();
    }
  }, [
    points,
    activeMask,
    projection,
    size,
    hover,
    selected,
    selectedSameplayer,
    neighborIndex,
  ]);

  const findNearest = (clientX: number, clientY: number): AtlasPoint | null => {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const cx = clientX - rect.left;
    const cy = clientY - rect.top;
    let best: { dist2: number; p: AtlasPoint } | null = null;
    for (let i = 0; i < points.length; i += 1) {
      if (!activeMask[i]) continue;
      const p = points[i];
      const { px, py } = projection(p);
      const dx = px - cx;
      const dy = py - cy;
      const d2 = dx * dx + dy * dy;
      if (d2 > 9 * 9) continue;
      if (!best || d2 < best.dist2) best = { dist2: d2, p };
    }
    return best ? best.p : null;
  };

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

  const clearFilters = () => {
    setFilter({});
    setSearchTerm("");
  };
  const filterActive =
    !!filter.map ||
    !!filter.matchup ||
    !!filter.player ||
    searchTerm.trim().length > 0;

  return (
    <div className="grid gap-4">
      <FilterBar
        searchTerm={searchTerm}
        onSearchChange={setSearchTerm}
        maps={mapsByCount}
        filter={filter}
        onFilterChange={setFilter}
        activeCount={activeCount}
        totalCount={points.length}
        canClear={filterActive}
        onClear={clearFilters}
      />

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
          {hover && !selected ? <HoverChip point={hover} /> : null}
        </div>
        <div className="grid gap-4">
          <SelectionCard
            selected={selected}
            onClear={() => setSelected(null)}
            cluster={neighbors?.cluster ?? null}
            onFocusPlayer={(sid) => setFilter((f) => ({ ...f, player: sid }))}
          />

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
                      className={`flex items-center gap-3 rounded-md border bg-muted/30 px-3 py-2 ${
                        n.is_hit ? "border-emerald-500/40" : "border-border"
                      }`}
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
                          <span className="font-medium">{displayName(n)}</span>
                          <span className="ml-2 text-muted-foreground">
                            {n.match_id}
                          </span>
                        </div>
                        <div className="flex gap-2 text-[10px] text-muted-foreground">
                          {n.map ? <span>{n.map}</span> : null}
                          <span className="font-mono">sid {n.steamid.slice(-8)}</span>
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
                projection of motor-encoder (7 channels, 128-d).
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
    </div>
  );
}

function FilterBar({
  searchTerm,
  onSearchChange,
  maps,
  filter,
  onFilterChange,
  activeCount,
  totalCount,
  canClear,
  onClear,
}: {
  searchTerm: string;
  onSearchChange: (v: string) => void;
  maps: string[];
  filter: AppliedFilter;
  onFilterChange: (f: AppliedFilter) => void;
  activeCount: number;
  totalCount: number;
  canClear: boolean;
  onClear: () => void;
}) {
  return (
    <Card>
      <CardContent className="grid gap-3 p-4">
        <div className="flex items-center gap-3">
          <div className="relative flex-1">
            <Search className="absolute left-2 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              className="pl-8"
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="search nickname, steamid suffix, or match-id..."
              value={searchTerm}
            />
          </div>
          <span className="whitespace-nowrap text-xs tabular-nums text-muted-foreground">
            showing {activeCount}/{totalCount}
          </span>
          {canClear ? (
            <Button onClick={onClear} size="sm" type="button" variant="outline">
              <X />
              Clear
            </Button>
          ) : null}
        </div>

        {maps.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs uppercase tracking-wide text-muted-foreground">
              map:
            </span>
            <FilterChip
              active={!filter.map}
              label="all"
              onClick={() => onFilterChange({ ...filter, map: null })}
            />
            {maps.map((m) => (
              <FilterChip
                active={filter.map === m}
                key={m}
                label={m}
                onClick={() => onFilterChange({ ...filter, map: m })}
              />
            ))}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function FilterChip({
  label,
  active,
  onClick,
}: {
  label: string;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      className={`rounded-md border px-2.5 py-1 text-xs transition-colors ${
        active
          ? "border-foreground/30 bg-accent text-accent-foreground"
          : "border-border bg-card hover:bg-accent/40"
      }`}
      onClick={onClick}
      type="button"
    >
      {label}
    </button>
  );
}

function HoverChip({ point }: { point: AtlasPoint }) {
  return (
    <div className="pointer-events-none absolute left-3 top-3 max-w-[80%] rounded-md border border-border bg-background/95 px-3 py-2 text-xs shadow-md">
      <div className="font-medium text-foreground">{displayName(point)}</div>
      <div className="truncate font-mono text-muted-foreground">{point.match_id}</div>
      <div className="flex gap-2 text-[10px] text-muted-foreground">
        {point.map ? <span>{point.map}</span> : null}
        <span>{point.n_segments} segs</span>
        <span className="font-mono">sid {point.steamid.slice(-10)}</span>
      </div>
    </div>
  );
}

function SelectionCard({
  selected,
  onClear,
  cluster,
  onFocusPlayer,
}: {
  selected: AtlasPoint | null;
  onClear: () => void;
  cluster: NeighborsResponse["cluster"] | null;
  onFocusPlayer: (sid: string) => void;
}) {
  return (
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
            <div className="flex items-center gap-3">
              <span
                className="inline-block size-4 rounded-full"
                style={{ background: colorFor(selected.steamid, false) }}
              />
              <div className="min-w-0 flex-1">
                <div className="truncate text-base font-semibold">
                  {displayName(selected)}
                </div>
                <div className="truncate font-mono text-[11px] text-muted-foreground">
                  sid {selected.steamid}
                </div>
              </div>
            </div>
            <SelectionRow label="Match" value={selected.match_id} />
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="rounded-md border border-border bg-muted/30 px-2.5 py-1.5">
                <p className="uppercase tracking-wide text-muted-foreground">map</p>
                <p className="font-mono">{selected.map ?? "—"}</p>
              </div>
              <div className="rounded-md border border-border bg-muted/30 px-2.5 py-1.5">
                <p className="uppercase tracking-wide text-muted-foreground">round-segments</p>
                <p className="font-mono tabular-nums">{selected.n_segments}</p>
              </div>
            </div>

            {cluster ? <ClusterCohesion cluster={cluster} /> : null}

            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() => onFocusPlayer(selected.steamid)}
                size="sm"
                type="button"
                variant="outline"
              >
                Filter to this player
              </Button>
              <Button onClick={onClear} size="sm" type="button" variant="outline">
                Clear selection
              </Button>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}

// Separation-scale thresholds. Tuned against the held-out recall benchmark:
// gaps under 0.02 are within model noise, 0.02-0.05 means a few stylistic
// neighbours share the shape, and >=0.05 corresponds to clusters that recall
// at >99% top-5.
const SEPARATION_BLURRY = 0.02;
const SEPARATION_CRISP = 0.05;
const SEPARATION_SCALE_MAX = 0.1;

type SepTone = "blurry" | "clear" | "crisp";

function classifySeparation(sep: number): SepTone {
  if (sep >= SEPARATION_CRISP) return "crisp";
  if (sep >= SEPARATION_BLURRY) return "clear";
  return "blurry";
}

function ClusterCohesion({
  cluster,
}: {
  cluster: NonNullable<NeighborsResponse["cluster"]>;
}) {
  const sep = cluster.separation;
  if (sep === null) {
    return (
      <div className="rounded-md border border-border bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
        Cohesion unavailable — not enough same-player matches in atlas.
      </div>
    );
  }

  const tone = classifySeparation(sep);
  const meta = {
    crisp: {
      label: "Crisp identity",
      dot: "bg-emerald-400",
      text: "text-emerald-300",
      line:
        "Clearly separated from every other player — the model can pick this player out reliably.",
    },
    clear: {
      label: "Clear",
      dot: "bg-amber-400",
      text: "text-amber-300",
      line:
        "Distinguishable, but a handful of players share a similar mouse style.",
    },
    blurry: {
      label: "Blurry",
      dot: "bg-rose-400",
      text: "text-rose-300",
      line:
        "Overlap with the nearest other player is near the model's noise floor.",
    },
  }[tone];

  const intra = cluster.intra_player_avg_cosine;
  const nearest = cluster.nearest_other_avg_cosine;

  return (
    <div className="grid gap-3 rounded-md border border-border bg-muted/30 px-3 py-3">
      <div className="flex items-center gap-2">
        <span className={`inline-block size-2.5 rounded-full ${meta.dot}`} />
        <strong className={`text-sm ${meta.text}`}>{meta.label}</strong>
        <span className="ml-auto font-mono text-[11px] tabular-nums text-muted-foreground">
          gap {sep >= 0 ? "+" : ""}
          {sep.toFixed(3)}
        </span>
      </div>

      <p className="text-xs leading-relaxed text-muted-foreground">{meta.line}</p>

      <SeparationScale value={sep} />

      <div className="flex justify-between border-t border-border/40 pt-2 font-mono text-[10px] tabular-nums text-muted-foreground">
        <span>self {intra !== null ? intra.toFixed(3) : "—"}</span>
        <span>
          nearest other {nearest !== null ? nearest.toFixed(3) : "—"}
        </span>
      </div>
    </div>
  );
}

function SeparationScale({ value }: { value: number }) {
  const clamped = Math.max(0, Math.min(value, SEPARATION_SCALE_MAX));
  const markerPct = (clamped / SEPARATION_SCALE_MAX) * 100;
  // Zone widths derived from thresholds against SCALE_MAX (0.02/0.05/0.10).
  const blurryWidth = (SEPARATION_BLURRY / SEPARATION_SCALE_MAX) * 100; // 20
  const clearEnd = (SEPARATION_CRISP / SEPARATION_SCALE_MAX) * 100; // 50
  const clearWidth = clearEnd - blurryWidth; // 30
  // Zone centres for labels.
  const blurryCenter = blurryWidth / 2;
  const clearCenter = blurryWidth + clearWidth / 2;
  const crispCenter = clearEnd + (100 - clearEnd) / 2;

  return (
    <div>
      <div
        className="relative h-2 overflow-hidden rounded-full bg-muted"
        role="img"
        aria-label={`Separation ${value.toFixed(3)} on a 0 to ${SEPARATION_SCALE_MAX} scale`}
      >
        <div
          className="absolute inset-y-0 left-0 bg-rose-500/35"
          style={{ width: `${blurryWidth}%` }}
        />
        <div
          className="absolute inset-y-0 bg-amber-500/35"
          style={{ left: `${blurryWidth}%`, width: `${clearWidth}%` }}
        />
        <div
          className="absolute inset-y-0 right-0 bg-emerald-500/35"
          style={{ left: `${clearEnd}%` }}
        />
        <div
          className="absolute inset-y-0 w-px bg-background/80"
          style={{ left: `${blurryWidth}%` }}
        />
        <div
          className="absolute inset-y-0 w-px bg-background/80"
          style={{ left: `${clearEnd}%` }}
        />
        <div
          className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-foreground ring-2 ring-background"
          style={{ left: `${markerPct}%` }}
        />
      </div>

      <div className="relative mt-1 h-3 text-[10px] uppercase tracking-wide">
        <span
          className="absolute -translate-x-1/2 text-rose-400/80"
          style={{ left: `${blurryCenter}%` }}
        >
          blurry
        </span>
        <span
          className="absolute -translate-x-1/2 text-amber-400/80"
          style={{ left: `${clearCenter}%` }}
        >
          clear
        </span>
        <span
          className="absolute -translate-x-1/2 text-emerald-400/80"
          style={{ left: `${crispCenter}%` }}
        >
          crisp
        </span>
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
