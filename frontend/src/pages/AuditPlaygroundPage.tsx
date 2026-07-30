import { useEffect, useMemo, useState } from "react";
import { FlaskConical, Play, RefreshCw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ErrorState } from "@/components/ui/states";
import { Skeleton } from "@/components/ui/skeleton";
import { apiClient } from "@/api/client";
import type { AuditInfo, AuditResponse } from "@/api/types";
import { useApiResource } from "@/hooks/useApiResource";

const PRESETS: { id: string; label: string; channels: number[]; magnitude_removed: boolean }[] = [
  { id: "all", label: "All channels (canonical)", channels: [0, 1, 2, 3, 4, 5, 6], magnitude_removed: false },
  { id: "mouse", label: "Mouse only (4 channels)", channels: [0, 1, 2, 3], magnitude_removed: false },
  { id: "crossgame", label: "Cross-game proxy", channels: [0, 1, 2, 3], magnitude_removed: true },
  { id: "firing", label: "Firing only", channels: [6], magnitude_removed: false },
  { id: "movement", label: "Movement only", channels: [4, 5], magnitude_removed: false },
];

export function AuditPlaygroundPage() {
  const info = useApiResource((signal) => apiClient.getMlAuditInfo(signal), []);
  const [channels, setChannels] = useState<Set<number>>(new Set([0, 1, 2, 3, 4, 5, 6]));
  const [magnitudeRemoved, setMagnitudeRemoved] = useState(false);
  const [audit, setAudit] = useState<AuditResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [autoRun, setAutoRun] = useState(true);

  const channelNames = info.data?.channel_names ?? [
    "d_yaw", "d_pitch", "d2_yaw", "d2_pitch", "speed", "v_z", "firing",
  ];
  const canonicalAt5 = info.data?.canonical_recall_at_5 ?? 0.993;

  const channelsArr = useMemo(() => Array.from(channels).sort((a, b) => a - b), [channels]);

  // Run eval on toggle (debounced).
  useEffect(() => {
    if (!autoRun) return;
    const controller = new AbortController();
    const t = window.setTimeout(() => {
      setLoading(true);
      setError(null);
      apiClient
        .runMlAudit(
          { channels_keep: channelsArr, magnitude_removed: magnitudeRemoved, ks: [1, 3, 5, 10] },
          controller.signal,
        )
        .then((res) => {
          if (controller.signal.aborted) return;
          setAudit(res);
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
    }, 250);
    return () => {
      controller.abort();
      window.clearTimeout(t);
    };
  }, [channelsArr, magnitudeRemoved, autoRun]);

  const runOnce = () => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .runMlAudit(
        { channels_keep: channelsArr, magnitude_removed: magnitudeRemoved, ks: [1, 3, 5, 10] },
        controller.signal,
      )
      .then(setAudit)
      .catch((cause) => {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(String(cause?.message ?? cause));
      })
      .finally(() => setLoading(false));
  };

  const toggleChannel = (idx: number) => {
    const next = new Set(channels);
    if (next.has(idx)) next.delete(idx);
    else next.add(idx);
    setChannels(next);
  };

  const applyPreset = (preset: (typeof PRESETS)[number]) => {
    setChannels(new Set(preset.channels));
    setMagnitudeRemoved(preset.magnitude_removed);
  };

  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FlaskConical className="size-5" />
            Audit Playground
          </CardTitle>
          <CardDescription>
            Toggle motor channels or strip absolute magnitude and watch the recall@K
            change on the same held-out set the canonical 99.3% was measured on
            ({info.data?.split ?? "by_player (test_fraction=0.2)"}).
          </CardDescription>
        </CardHeader>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Controls</CardTitle>
            <CardDescription>
              Channels left unchecked are zeroed before the forward pass.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4">
            <div className="grid gap-2">
              <p className="text-xs uppercase tracking-wide text-muted-foreground">
                Presets
              </p>
              <div className="flex flex-wrap gap-1">
                {PRESETS.map((preset) => (
                  <Button
                    key={preset.id}
                    onClick={() => applyPreset(preset)}
                    size="sm"
                    type="button"
                    variant="outline"
                  >
                    {preset.label}
                  </Button>
                ))}
              </div>
            </div>

            <div className="grid gap-2">
              <p className="text-xs uppercase tracking-wide text-muted-foreground">
                Channels
              </p>
              <div className="grid grid-cols-2 gap-2">
                {channelNames.map((name, idx) => {
                  const checked = channels.has(idx);
                  const subsystem = idx <= 3 ? "mouse" : idx <= 5 ? "move" : "fire";
                  const subsystemColor =
                    subsystem === "mouse"
                      ? "text-sky-300"
                      : subsystem === "move"
                        ? "text-amber-300"
                        : "text-rose-300";
                  return (
                    <label
                      key={name}
                      className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm transition-colors ${
                        checked
                          ? "border-foreground/30 bg-accent/40"
                          : "border-border bg-muted/40 text-muted-foreground"
                      }`}
                    >
                      <input
                        checked={checked}
                        className="size-4 accent-foreground"
                        onChange={() => toggleChannel(idx)}
                        type="checkbox"
                      />
                      <span className="flex-1 font-mono">{name}</span>
                      <span className={`text-[10px] uppercase ${subsystemColor}`}>
                        {subsystem}
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>

            <label className="flex items-center gap-3 rounded-md border border-border bg-muted/40 px-3 py-2 text-sm">
              <input
                checked={magnitudeRemoved}
                className="size-4 accent-foreground"
                onChange={(e) => setMagnitudeRemoved(e.target.checked)}
                type="checkbox"
              />
              <div className="flex-1">
                <div className="font-medium">Magnitude removed</div>
                <div className="text-xs text-muted-foreground">
                  Per-segment unit-variance — strips the absolute scale (sens/DPI).
                </div>
              </div>
            </label>

            <div className="flex items-center justify-between gap-3">
              <label className="flex items-center gap-2 text-sm text-muted-foreground">
                <input
                  checked={autoRun}
                  className="size-4 accent-foreground"
                  onChange={(e) => setAutoRun(e.target.checked)}
                  type="checkbox"
                />
                Auto-run on changes
              </label>
              <Button
                disabled={loading || autoRun}
                onClick={runOnce}
                size="sm"
                type="button"
                variant="default"
              >
                {loading ? (
                  <RefreshCw className="animate-spin" />
                ) : (
                  <Play />
                )}
                Run eval
              </Button>
            </div>
          </CardContent>
        </Card>

        <div className="grid gap-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">Recall@K</CardTitle>
              <CardDescription>
                Reference (canonical, all channels, magnitude on): recall@5 ={" "}
                <strong className="text-foreground">{(canonicalAt5 * 100).toFixed(1)}%</strong>.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {info.error ? (
                <ErrorState message={info.error} onRetry={info.refetch} title="API error" />
              ) : error ? (
                <ErrorState message={error} title="Audit failed" />
              ) : loading && !audit ? (
                <Skeleton className="h-32 w-full" />
              ) : audit ? (
                <div className="grid gap-3">
                  <div className="grid grid-cols-4 gap-3">
                    {[1, 3, 5, 10].map((k) => {
                      const value = audit.recall[`@${k}`] ?? 0;
                      return (
                        <RecallTile
                          highlighted={k === 5}
                          k={k}
                          key={k}
                          reference={k === 5 ? canonicalAt5 : null}
                          value={value}
                        />
                      );
                    })}
                  </div>
                  <SummaryStrip audit={audit} />
                </div>
              ) : (
                <p className="text-muted-foreground text-sm">No results yet.</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">Interpretation</CardTitle>
            </CardHeader>
            <CardContent className="text-sm">
              <ul className="grid gap-2 text-muted-foreground">
                <li>
                  <strong className="text-foreground">recall@5 ≈ 99%</strong> = each
                  player's other matches are found as nearest neighbours.
                </li>
                <li>
                  <strong className="text-foreground">≈ 30%</strong> = chance level
                  (shuffled steamids / random vectors).
                </li>
                <li>
                  Drop on <strong className="text-foreground">mouse only</strong> is
                  small → identity lives in mouse motion, not movement / firing.
                </li>
                <li>
                  Drop on{" "}
                  <strong className="text-foreground">magnitude removed</strong> is
                  small → identity is in the shape, not the absolute mouse magnitude.
                </li>
              </ul>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

function RecallTile({
  k,
  value,
  reference,
  highlighted,
}: {
  k: number;
  value: number;
  reference: number | null;
  highlighted: boolean;
}) {
  const delta = reference !== null ? value - reference : null;
  return (
    <div
      className={`grid gap-1 rounded-md border p-4 ${
        highlighted ? "border-foreground/30 bg-accent/30" : "border-border bg-muted/40"
      }`}
    >
      <p className="text-xs uppercase tracking-wide text-muted-foreground">
        recall@{k}
      </p>
      <p className="font-mono text-3xl font-semibold tabular-nums">
        {(value * 100).toFixed(1)}%
      </p>
      {delta !== null ? (
        <p
          className={`font-mono text-xs ${
            delta > 0
              ? "text-emerald-400"
              : delta < 0
                ? "text-amber-400"
                : "text-muted-foreground"
          }`}
        >
          {delta >= 0 ? "+" : ""}
          {(delta * 100).toFixed(1)} pp vs canonical
        </p>
      ) : null}
    </div>
  );
}

function SummaryStrip({ audit }: { audit: AuditResponse }) {
  return (
    <div className="grid gap-2 rounded-md border border-border bg-muted/30 p-3 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-muted-foreground">channels kept</span>
        {audit.channels_kept.length === 0 ? (
          <Badge variant="destructive">none</Badge>
        ) : (
          audit.channels_kept.map((c) => (
            <Badge key={c} variant="success">
              {c}
            </Badge>
          ))
        )}
      </div>
      {audit.channels_zeroed.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-muted-foreground">zeroed</span>
          {audit.channels_zeroed.map((c) => (
            <Badge key={c} variant="muted">
              {c}
            </Badge>
          ))}
        </div>
      ) : null}
      <div className="flex items-center gap-2 text-muted-foreground">
        <span>magnitude {audit.magnitude_removed ? "removed" : "kept"}</span>
        <span>·</span>
        <span>
          {audit.n_queries} queries · {audit.n_pool_entries} pool
        </span>
      </div>
    </div>
  );
}
