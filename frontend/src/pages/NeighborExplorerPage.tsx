import { useEffect, useMemo, useState } from "react";
import { Search, Target } from "lucide-react";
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
import type { AtlasPoint, NeighborsResponse } from "@/api/types";
import { useApiResource } from "@/hooks/useApiResource";

const K_OPTIONS = [3, 5, 10, 20, 50];

export function NeighborExplorerPage() {
  const atlas = useApiResource((signal) => apiClient.getMlAtlas(signal), []);

  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<AtlasPoint | null>(null);
  const [k, setK] = useState(10);
  const [neighbors, setNeighbors] = useState<NeighborsResponse | null>(null);
  const [neighborsLoading, setNeighborsLoading] = useState(false);
  const [neighborsError, setNeighborsError] = useState<string | null>(null);

  const points = atlas.data?.points ?? [];

  // Filter & rank points by query string (matches both steamid and match_id).
  const filteredPoints = useMemo(() => {
    if (!points.length) return [];
    const q = query.trim().toLowerCase();
    if (!q) {
      // No query: show first 80 deterministically (sorted by steamid then match).
      return [...points].sort((a, b) =>
        a.steamid === b.steamid
          ? a.match_id.localeCompare(b.match_id)
          : a.steamid.localeCompare(b.steamid),
      ).slice(0, 80);
    }
    const scored: { p: AtlasPoint; score: number }[] = [];
    for (const p of points) {
      const sidMatch = p.steamid.toLowerCase().includes(q);
      const matchMatch = p.match_id.toLowerCase().includes(q);
      if (!sidMatch && !matchMatch) continue;
      // Prioritise match_id matches (more human-readable) over steamid suffix.
      scored.push({ p, score: (matchMatch ? 2 : 0) + (sidMatch ? 1 : 0) });
    }
    scored.sort((a, b) => b.score - a.score || a.p.match_id.localeCompare(b.p.match_id));
    return scored.slice(0, 80).map((x) => x.p);
  }, [points, query]);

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
        { steamid: selected.steamid, match_id: selected.match_id, k },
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
  }, [selected, k]);

  const hitCount = neighbors?.neighbors.filter((n) => n.is_hit).length ?? 0;
  const ceiling = neighbors?.same_player_in_atlas ?? 0;
  const recallAtK =
    neighbors && ceiling > 0 ? Math.min(hitCount, ceiling) / Math.min(k, ceiling) : null;

  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Neighbor Explorer</CardTitle>
          <CardDescription>
            Pick a (player, match) point and inspect the top-K nearest by cosine in the
            motor-encoder embedding. Use this to investigate specific identities or
            spot-check the recall behaviour for a player.
          </CardDescription>
        </CardHeader>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Search (player, match)</CardTitle>
            <CardDescription>
              Type any part of a match-id (e.g. <code>vitality</code>) or a steamid
              suffix.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3">
            <div className="relative">
              <Search className="absolute left-2 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                className="pl-8"
                onChange={(e) => setQuery(e.target.value)}
                placeholder="vitality, donk, 195..."
                value={query}
              />
            </div>
            {atlas.isLoading && atlas.data === null ? (
              <LoadingCards />
            ) : atlas.error ? (
              <ErrorState
                message={atlas.error}
                onRetry={atlas.refetch}
                title="Could not load atlas"
              />
            ) : (
              <div className="max-h-[480px] overflow-auto rounded-md border border-border bg-muted/30">
                {filteredPoints.length === 0 ? (
                  <p className="px-3 py-6 text-center text-sm text-muted-foreground">
                    No (player, match) matches.
                  </p>
                ) : (
                  <ul className="divide-y divide-border">
                    {filteredPoints.map((p) => {
                      const isSelected =
                        selected &&
                        selected.steamid === p.steamid &&
                        selected.match_id === p.match_id;
                      return (
                        <li key={`${p.steamid}-${p.match_id}`}>
                          <button
                            className={`flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm transition-colors hover:bg-accent/40 ${
                              isSelected ? "bg-accent/60" : ""
                            }`}
                            onClick={() => setSelected(p)}
                            type="button"
                          >
                            <div className="min-w-0">
                              <div className="truncate font-mono text-xs">
                                {p.match_id}
                              </div>
                              <div className="font-mono text-[10px] text-muted-foreground">
                                sid {p.steamid.slice(-10)} · {p.n_segments} segs
                              </div>
                            </div>
                            {isSelected ? (
                              <Target className="size-4 shrink-0 text-emerald-300" />
                            ) : null}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            )}
            <p className="text-xs text-muted-foreground">
              {filteredPoints.length} shown · {points.length} total
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-3 pb-3">
            <div>
              <CardTitle className="text-base">Top-K nearest</CardTitle>
              <CardDescription>
                Hit = same player different match. Green border = hit.
              </CardDescription>
            </div>
            <KSelector k={k} onChange={setK} />
          </CardHeader>
          <CardContent className="grid gap-3 text-sm">
            {!selected ? (
              <p className="text-muted-foreground">
                Pick a (player, match) on the left to compute neighbours.
              </p>
            ) : neighborsLoading ? (
              <Skeleton className="h-48 w-full" />
            ) : neighborsError ? (
              <p className="text-red-400">{neighborsError}</p>
            ) : neighbors ? (
              <>
                <div className="grid grid-cols-3 gap-3">
                  <Stat
                    label={`Hits in top-${k}`}
                    value={`${hitCount}/${Math.min(k, ceiling || k)}`}
                  />
                  <Stat label="Same-player ceiling" value={String(ceiling)} />
                  <Stat
                    label="recall@K"
                    value={recallAtK === null ? "—" : recallAtK.toFixed(3)}
                  />
                </div>
                <div className="grid gap-2">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">
                    Query
                  </p>
                  <div className="rounded-md border border-border bg-muted/40 px-3 py-2 font-mono text-xs">
                    <div>{selected.match_id}</div>
                    <div className="text-muted-foreground">sid {selected.steamid}</div>
                  </div>
                </div>
                <div className="grid gap-2">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">
                    Neighbours by cosine similarity
                  </p>
                  <ol className="grid gap-2">
                    {neighbors.neighbors.map((n, i) => (
                      <NeighborRow key={`${n.steamid}-${n.match_id}-${i}`} n={n} rank={i + 1} />
                    ))}
                  </ol>
                </div>
              </>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function KSelector({
  k,
  onChange,
}: {
  k: number;
  onChange: (next: number) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1 rounded-md border border-border bg-muted/40 p-0.5">
      {K_OPTIONS.map((value) => (
        <Button
          className="px-2.5"
          key={value}
          onClick={() => onChange(value)}
          size="sm"
          type="button"
          variant={value === k ? "default" : "ghost"}
        >
          K={value}
        </Button>
      ))}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border border-border bg-muted/40 p-3">
      <p className="text-xs uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="mt-1 font-mono text-lg font-semibold tabular-nums">{value}</p>
    </div>
  );
}

function NeighborRow({
  n,
  rank,
}: {
  n: { steamid: string; match_id: string; similarity: number; is_hit: boolean };
  rank: number;
}) {
  // Cosine bar — cos ~0.95-1.0 typical, so emphasise the visible range.
  const lo = 0.7;
  const fraction = Math.max(0, Math.min(1, (n.similarity - lo) / (1 - lo)));
  return (
    <li
      className={`rounded-md border bg-muted/20 px-3 py-2 ${
        n.is_hit ? "border-emerald-500/40" : "border-border"
      }`}
    >
      <div className="flex items-center gap-3 text-xs">
        <span className="w-6 text-right font-mono text-muted-foreground">{rank}</span>
        <Badge variant={n.is_hit ? "success" : "destructive"}>
          {n.is_hit ? "hit" : "miss"}
        </Badge>
        <div className="min-w-0 flex-1">
          <div className="truncate font-mono">{n.match_id}</div>
          <div className="font-mono text-[10px] text-muted-foreground">
            sid {n.steamid.slice(-10)}
          </div>
        </div>
        <span className="w-14 text-right font-mono tabular-nums">
          {n.similarity.toFixed(3)}
        </span>
      </div>
      <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-muted">
        <div
          className={`h-full ${n.is_hit ? "bg-emerald-400" : "bg-red-400"}`}
          style={{ width: `${(fraction * 100).toFixed(1)}%` }}
        />
      </div>
    </li>
  );
}
