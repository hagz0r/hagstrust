import { useEffect, useMemo, useState } from "react";
import { Fingerprint, Search, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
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
import type {
  IdentifyMatchResponse,
  RoundIdentity,
} from "@/api/types";
import { useApiResource } from "@/hooks/useApiResource";

export function RoundIdentifierPage() {
  const list = useApiResource(
    (signal) => apiClient.listIdentifiableMatches(signal),
    [],
  );
  const [query, setQuery] = useState("");
  const [selectedMatch, setSelectedMatch] = useState<string | null>(null);
  const [identity, setIdentity] = useState<IdentifyMatchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const filteredMatches = useMemo(() => {
    const items = list.data?.matches ?? [];
    if (!items.length) return [];
    const q = query.trim().toLowerCase();
    if (!q) return items.slice(0, 60);
    return items.filter((m) => m.match_id.toLowerCase().includes(q)).slice(0, 60);
  }, [list.data, query]);

  useEffect(() => {
    if (!selectedMatch) {
      setIdentity(null);
      setError(null);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .identifyMatch({ match_id: selectedMatch, k: 3 }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setIdentity(res);
      })
      .catch((cause) => {
        if (controller.signal.aborted) return;
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(String(cause?.message ?? cause));
      })
      .finally(() => {
        if (controller.signal.aborted) return;
        setLoading(false);
      });
    return () => controller.abort();
  }, [selectedMatch]);

  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Fingerprint className="size-5" />
            Round Identifier
          </CardTitle>
          <CardDescription>
            Pick any match. For every (player, round) in that match the model is given
            ONE 64-second motor tensor and asked to predict the player from the rest of
            the corpus. Match's own entries are excluded so a player cannot match
            themselves trivially.
          </CardDescription>
        </CardHeader>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Pick a match</CardTitle>
            <CardDescription>{list.data?.count ?? 0} matches available.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3">
            <div className="relative">
              <Search className="absolute left-2 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                className="pl-8"
                onChange={(e) => setQuery(e.target.value)}
                placeholder="search match-id..."
                value={query}
              />
            </div>
            {list.isLoading && list.data === null ? (
              <LoadingCards />
            ) : list.error ? (
              <ErrorState
                message={list.error}
                onRetry={list.refetch}
                title="Could not load matches"
              />
            ) : (
              <div className="max-h-[520px] overflow-auto rounded-md border border-border bg-muted/30">
                <ul className="divide-y divide-border">
                  {filteredMatches.map((m) => {
                    const isSelected = m.match_id === selectedMatch;
                    return (
                      <li key={m.match_id}>
                        <button
                          className={`flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm transition-colors hover:bg-accent/40 ${
                            isSelected ? "bg-accent/60" : ""
                          }`}
                          onClick={() => setSelectedMatch(m.match_id)}
                          type="button"
                        >
                          <span className="truncate font-mono text-xs">
                            {m.match_id}
                          </span>
                          <Badge variant="muted">{m.n_players}p</Badge>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </CardContent>
        </Card>

        <div className="grid gap-4">
          {!selectedMatch ? (
            <Card>
              <CardContent className="p-8 text-center text-sm text-muted-foreground">
                Pick a match on the left to run per-round identification.
              </CardContent>
            </Card>
          ) : loading && !identity ? (
            <Skeleton className="h-64" />
          ) : error ? (
            <ErrorState message={error} title="Identify failed" />
          ) : identity ? (
            <IdentityResults identity={identity} />
          ) : null}
        </div>
      </div>
    </div>
  );
}

function IdentityResults({ identity }: { identity: IdentifyMatchResponse }) {
  const { overall_top1_accuracy, n_rounds, n_players, per_player, rounds } = identity;

  // Group rounds by player to render the per-row grid.
  const byPlayer = useMemo(() => {
    const m = new Map<string, RoundIdentity[]>();
    for (const r of rounds) {
      const arr = m.get(r.steamid) ?? [];
      arr.push(r);
      m.set(r.steamid, arr);
    }
    for (const arr of m.values()) arr.sort((a, b) => a.round_num - b.round_num);
    return Array.from(m.entries()).sort((a, b) => {
      const aAcc = a[1].filter((r) => r.top1_hit).length / a[1].length;
      const bAcc = b[1].filter((r) => r.top1_hit).length / b[1].length;
      return bAcc - aAcc;
    });
  }, [rounds]);

  return (
    <>
      <div className="grid gap-3 md:grid-cols-3">
        <Stat
          label="Per-round top-1 accuracy"
          value={`${(overall_top1_accuracy * 100).toFixed(1)}%`}
        />
        <Stat label="Rounds" value={String(n_rounds)} />
        <Stat label="Players in match" value={String(n_players)} />
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Per-player breakdown</CardTitle>
          <CardDescription>
            How often the model's top-1 guess for that player's single rounds is
            correct. Hit = the nearest atlas (player, match) is the same player.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-muted-foreground">
                <th className="pb-2">Player (steamid)</th>
                <th className="pb-2 text-right">Rounds</th>
                <th className="pb-2 text-right">Top-1 hits</th>
                <th className="pb-2 text-right">Accuracy</th>
              </tr>
            </thead>
            <tbody>
              {per_player.map((p) => (
                <tr className="border-t border-border" key={p.steamid}>
                  <td className="py-2 font-mono text-xs">{p.steamid.slice(-12)}</td>
                  <td className="py-2 text-right tabular-nums">{p.n_rounds}</td>
                  <td className="py-2 text-right tabular-nums">{p.top1_correct}</td>
                  <td className="py-2 text-right">
                    <span
                      className={`font-mono tabular-nums ${
                        p.accuracy >= 0.9
                          ? "text-emerald-300"
                          : p.accuracy >= 0.5
                            ? "text-amber-300"
                            : "text-rose-300"
                      }`}
                    >
                      {(p.accuracy * 100).toFixed(0)}%
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Round-by-round grid</CardTitle>
          <CardDescription>
            Each row = one player. Each cell = top-1 hit (green) or miss (red) on that
            round's single 64-second motor tensor.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-auto">
            <div className="grid gap-1">
              {byPlayer.map(([steamid, items]) => (
                <PlayerRow items={items} key={steamid} steamid={steamid} />
              ))}
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Missed rounds — top predictions</CardTitle>
          <CardDescription>
            Up to 12 misses with what the model predicted instead.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {rounds.filter((r) => !r.top1_hit).length === 0 ? (
            <p className="text-sm text-muted-foreground">No misses on this match.</p>
          ) : (
            <ul className="grid gap-2">
              {rounds
                .filter((r) => !r.top1_hit)
                .slice(0, 12)
                .map((r, i) => (
                  <MissRow key={`${r.steamid}-${r.round_num}-${i}`} round={r} />
                ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </>
  );
}

function PlayerRow({ steamid, items }: { steamid: string; items: RoundIdentity[] }) {
  const correct = items.filter((r) => r.top1_hit).length;
  const acc = items.length ? correct / items.length : 0;
  return (
    <div className="flex items-center gap-3">
      <div className="w-32 shrink-0">
        <div className="font-mono text-[11px]">sid {steamid.slice(-10)}</div>
        <div className="text-[10px] text-muted-foreground">
          {correct}/{items.length} ({(acc * 100).toFixed(0)}%)
        </div>
      </div>
      <div className="flex flex-1 flex-wrap gap-0.5">
        {items.map((r) => (
          <span
            className={`grid size-5 place-items-center rounded-sm text-[10px] font-mono ${
              r.top1_hit
                ? "bg-emerald-500/30 text-emerald-200"
                : "bg-rose-500/30 text-rose-200"
            }`}
            key={r.round_num}
            title={`round ${r.round_num} · ${r.top1_hit ? "hit" : "miss"}`}
          >
            {r.round_num}
          </span>
        ))}
      </div>
    </div>
  );
}

function MissRow({ round }: { round: RoundIdentity }) {
  const top1 = round.predictions[0];
  return (
    <li className="grid grid-cols-[auto_1fr_auto] items-center gap-3 rounded-md border border-rose-500/30 bg-rose-500/5 px-3 py-2">
      <X className="size-4 text-rose-400" />
      <div className="min-w-0 text-xs">
        <div>
          <span className="text-muted-foreground">round </span>
          <span className="font-mono">{round.round_num}</span>
          <span className="text-muted-foreground"> · true sid </span>
          <span className="font-mono">{round.steamid.slice(-10)}</span>
        </div>
        <div className="mt-0.5 text-muted-foreground">
          predicted{" "}
          <span className="font-mono text-foreground">
            sid {top1?.steamid.slice(-10) ?? "?"}
          </span>{" "}
          from{" "}
          <span className="font-mono text-foreground">{top1?.match_id ?? "?"}</span>
        </div>
      </div>
      <span className="font-mono text-xs tabular-nums">
        {top1 ? top1.similarity.toFixed(3) : "—"}
      </span>
    </li>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardContent className="grid gap-1 p-4">
        <p className="text-xs uppercase tracking-wide text-muted-foreground">
          {label}
        </p>
        <p className="font-mono text-2xl font-semibold tabular-nums">{value}</p>
      </CardContent>
    </Card>
  );
}

