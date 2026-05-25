import { useEffect, useMemo, useRef, useState } from "react";
import {
  CircleAlert,
  Eye,
  EyeOff,
  Loader2,
  Map as MapIcon,
  Pause,
  Play,
  RefreshCw,
  Rewind,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { apiClient } from "@/api/client";
import type {
  MapData,
  MatchListItem,
  MatchPositionsResponse,
  PositionPlayer,
  PositionPoint,
} from "@/api/types";
import { useApiResource } from "@/hooks/useApiResource";
import { cn } from "@/lib/utils";

type SideFilter = "all" | "ct" | "t";
type RenderMode = "dots" | "lines" | "playback";

type PlaybackState = {
  round: number;
  currentTick: number;
  roundStartTick: number;
  roundEndTick: number;
};

const SIDE_COLOURS: Record<string, string> = {
  ct: "#60a5fa", // sky-400
  t: "#fb923c", // orange-400
  unknown: "#9ca3af",
};

const PLAYER_PALETTE = [
  "#60a5fa",
  "#fb923c",
  "#a78bfa",
  "#34d399",
  "#f472b6",
  "#facc15",
  "#22d3ee",
  "#fb7185",
  "#4ade80",
  "#c084fc",
];

export function HeatmapPage() {
  const matches = useApiResource((signal) => apiClient.listMatches(signal), []);
  const [selectedMatchId, setSelectedMatchId] = useState<string | null>(null);

  const matchList = matches.data?.matches ?? [];
  const renderable = useMemo(
    () => matchList.filter((m) => m.has_source_demo),
    [matchList],
  );

  useEffect(() => {
    if (selectedMatchId === null && renderable.length > 0) {
      setSelectedMatchId(renderable[0].match_id);
    }
  }, [renderable, selectedMatchId]);

  if (matches.isLoading && matches.data === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Position heatmap</CardTitle>
        </CardHeader>
        <CardContent>
          <Skeleton className="h-4 w-1/3" />
        </CardContent>
      </Card>
    );
  }

  if (matches.error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Position heatmap</CardTitle>
        </CardHeader>
        <CardContent>
          <ErrorState
            message={matches.error}
            onRetry={matches.refetch}
            title="Cannot load matches"
          />
        </CardContent>
      </Card>
    );
  }

  if (renderable.length === 0) {
    return (
      <Card>
        <CardContent className="pt-6">
          <EmptyState
            description={
              matchList.length === 0
                ? "Parse at least one demo via Analyze to populate the heatmap."
                : "Every parsed match has lost its source demo file. The original .dem must be on disk for position extraction."
            }
            title="No demos available to render"
          />
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <MapIcon size={18} />
            Position heatmap
          </CardTitle>
          <CardDescription>
            Player tick positions overlaid on the actual map radar. First load
            of any match re-parses the demo (slow); the result is cached on
            disk so subsequent loads are instant.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <MatchSelector
            matches={renderable}
            onSelect={setSelectedMatchId}
            selectedMatchId={selectedMatchId}
          />
        </CardContent>
      </Card>
      {selectedMatchId ? (
        <HeatmapViewer key={selectedMatchId} matchId={selectedMatchId} />
      ) : null}
    </div>
  );
}

function MatchSelector({
  matches,
  selectedMatchId,
  onSelect,
}: {
  matches: MatchListItem[];
  selectedMatchId: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <div className="grid gap-1.5">
      <Label className="text-xs uppercase tracking-wide text-muted-foreground">
        Match
      </Label>
      <div className="flex flex-wrap gap-1.5">
        {matches.map((match) => {
          const isActive = match.match_id === selectedMatchId;
          return (
            <button
              aria-pressed={isActive}
              className={cn(
                "rounded-md border border-border px-3 py-1.5 text-xs font-medium transition-colors",
                isActive
                  ? "bg-accent text-accent-foreground"
                  : "bg-card text-muted-foreground hover:text-foreground",
              )}
              key={match.match_id}
              onClick={() => onSelect(match.match_id)}
              type="button"
            >
              <span className="font-medium">{match.external_match_id}</span>
              {match.map_name ? (
                <span className="ml-1.5 text-[10px] uppercase tracking-wide text-muted-foreground">
                  {match.map_name.replace(/^de_/, "")}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function HeatmapViewer({ matchId }: { matchId: string }) {
  const positions = useApiResource(
    (signal) => apiClient.getMatchPositions(matchId, signal),
    [matchId],
  );

  if (positions.isLoading && positions.data === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Loading positions</CardTitle>
          <CardDescription>
            First load re-parses the demo via awpy — this can take 1-3 minutes.
            Subsequent loads of the same match are instant.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex items-center gap-3 py-12 text-sm text-muted-foreground">
          <Loader2 className="animate-spin" />
          Streaming ticks from the demo…
        </CardContent>
      </Card>
    );
  }

  if (positions.error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Position extraction failed</CardTitle>
        </CardHeader>
        <CardContent>
          <ErrorState
            message={positions.error}
            onRetry={positions.refetch}
            title="Cannot load positions"
          />
        </CardContent>
      </Card>
    );
  }

  if (!positions.data) return null;

  return <HeatmapCanvasCard data={positions.data} onRefresh={positions.refetch} />;
}

function HeatmapCanvasCard({
  data,
  onRefresh,
}: {
  data: MatchPositionsResponse;
  onRefresh: () => void;
}) {
  const mapName = data.map_name ?? "de_dust2";
  const mapData = useApiResource(
    (signal) => apiClient.getMapData(mapName, signal),
    [mapName],
  );

  const allRounds = useMemo(() => {
    const set = new Set<number>();
    for (const player of data.players) {
      for (const pt of player.points) {
        if (pt.round != null) set.add(pt.round);
      }
    }
    return Array.from(set).sort((a, b) => a - b);
  }, [data]);

  const minRound = allRounds[0] ?? 1;
  const maxRound = allRounds[allRounds.length - 1] ?? (data.total_rounds ?? 1);

  const [roundFrom, setRoundFrom] = useState(minRound);
  const [roundTo, setRoundTo] = useState(maxRound);
  const [sideFilter, setSideFilter] = useState<SideFilter>("all");
  const [colourBy, setColourBy] = useState<"side" | "player">("side");
  const [renderMode, setRenderMode] = useState<RenderMode>("dots");

  const [playbackRound, setPlaybackRound] = useState<number>(minRound);
  const [playbackTimeSec, setPlaybackTimeSec] = useState<number>(0);
  const [playing, setPlaying] = useState(false);
  const [playbackSpeed, setPlaybackSpeed] = useState(1);

  const playbackBounds = useMemo(() => {
    const key = String(playbackRound);
    const start = data.round_start_ticks?.[key];
    const end = data.round_end_ticks?.[key];
    return {
      start: start ?? 0,
      end: end ?? 0,
    };
  }, [data, playbackRound]);

  const roundDurationSec = useMemo(() => {
    const ticks = Math.max(0, playbackBounds.end - playbackBounds.start);
    return ticks / Math.max(1, data.tickrate || 64);
  }, [data, playbackBounds]);

  // Reset playback time when switching rounds.
  useEffect(() => {
    setPlaybackTimeSec(0);
    setPlaying(false);
  }, [playbackRound]);

  // Drive the playback clock from requestAnimationFrame so it stays
  // smooth without re-rendering the canvas more than needed.
  useEffect(() => {
    if (!playing) return;
    let cancelled = false;
    let last = performance.now();
    let frame = 0;
    const step = (now: number) => {
      if (cancelled) return;
      const dt = (now - last) / 1000;
      last = now;
      setPlaybackTimeSec((prev) => {
        const next = prev + dt * playbackSpeed;
        if (next >= roundDurationSec) {
          setPlaying(false);
          return roundDurationSec;
        }
        return next;
      });
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
    };
  }, [playing, playbackSpeed, roundDurationSec]);

  const playbackState: PlaybackState | null = useMemo(() => {
    if (renderMode !== "playback") return null;
    return {
      round: playbackRound,
      currentTick:
        playbackBounds.start +
        Math.floor(playbackTimeSec * (data.tickrate || 64)),
      roundStartTick: playbackBounds.start,
      roundEndTick: playbackBounds.end,
    };
  }, [renderMode, playbackRound, playbackBounds, playbackTimeSec, data.tickrate]);

  useEffect(() => {
    setRoundFrom(minRound);
    setRoundTo(maxRound);
  }, [minRound, maxRound]);

  const initialSelection = useMemo(() => {
    const set = new Set<string>();
    for (const player of data.players) {
      const key = playerKey(player);
      if (key) set.add(key);
    }
    return set;
  }, [data]);
  const [selectedPlayers, setSelectedPlayers] = useState<Set<string>>(initialSelection);
  useEffect(() => setSelectedPlayers(initialSelection), [initialSelection]);

  function togglePlayer(key: string) {
    setSelectedPlayers((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div>
          <CardTitle className="flex items-center gap-2">
            <MapIcon size={18} />
            {data.external_match_id}
            {data.map_name ? (
              <Badge variant="muted">{data.map_name}</Badge>
            ) : null}
          </CardTitle>
          <CardDescription>
            {totalPointCount(data).toLocaleString()} downsampled positions ·{" "}
            {data.players.length} players ·{" "}
            {data.total_rounds ?? "?"} rounds
          </CardDescription>
        </div>
        <Button onClick={onRefresh} size="sm" type="button" variant="outline">
          <RefreshCw />
          Refresh
        </Button>
      </CardHeader>
      <CardContent className="grid gap-5">
        <div className="grid gap-5 xl:grid-cols-[280px_1fr]">
          <div className="grid gap-4">
            <ControlBlock label="Render">
              <SegmentedToggle
                onChange={setRenderMode}
                options={[
                  { value: "dots", label: "Dots" },
                  { value: "lines", label: "Lines" },
                  { value: "playback", label: "Playback" },
                ]}
                value={renderMode}
              />
            </ControlBlock>

            {renderMode === "playback" ? (
              <PlaybackControls
                allRounds={allRounds}
                isPlaying={playing}
                onRoundChange={setPlaybackRound}
                onSeek={setPlaybackTimeSec}
                onSpeedChange={setPlaybackSpeed}
                onTogglePlay={() => setPlaying((p) => !p)}
                playbackRound={playbackRound}
                playbackSpeed={playbackSpeed}
                playbackTimeSec={playbackTimeSec}
                roundDurationSec={roundDurationSec}
              />
            ) : null}

            <ControlBlock label="Side">
              <SegmentedToggle
                onChange={setSideFilter}
                options={[
                  { value: "all", label: "Both" },
                  { value: "ct", label: "CT only" },
                  { value: "t", label: "T only" },
                ]}
                value={sideFilter}
              />
            </ControlBlock>

            <ControlBlock label="Colour by">
              <SegmentedToggle
                onChange={setColourBy}
                options={[
                  { value: "side", label: "Side" },
                  { value: "player", label: "Player" },
                ]}
                value={colourBy}
              />
            </ControlBlock>

            {renderMode !== "playback" ? (
              <ControlBlock label={`Rounds (${roundFrom}-${roundTo})`}>
                <div className="grid gap-2">
                  <RangeSlider
                    label="from"
                    max={maxRound}
                    min={minRound}
                    onChange={(v) => setRoundFrom(Math.min(v, roundTo))}
                    value={roundFrom}
                  />
                  <RangeSlider
                    label="to"
                    max={maxRound}
                    min={minRound}
                    onChange={(v) => setRoundTo(Math.max(v, roundFrom))}
                    value={roundTo}
                  />
                </div>
              </ControlBlock>
            ) : null}

            <Separator />

            <PlayerToggleList
              colourBy={colourBy}
              onToggle={togglePlayer}
              players={data.players}
              selectedPlayers={selectedPlayers}
            />
          </div>

          <div className="grid gap-2">
            <HeatmapCanvas
              colourBy={colourBy}
              data={data}
              mapData={mapData.data ?? null}
              mapData_error={mapData.error}
              mapData_loading={mapData.isLoading}
              mapName={mapName}
              playbackState={playbackState}
              renderMode={renderMode}
              roundFrom={roundFrom}
              roundTo={roundTo}
              selectedPlayers={selectedPlayers}
              sideFilter={sideFilter}
            />
            {mapData.error ? (
              <Alert variant="destructive">
                <CircleAlert />
                <AlertTitle>Coordinate transform unavailable</AlertTitle>
                <AlertDescription>
                  {mapData.error}. Falling back to world units; positions
                  still render but the radar background may not align.
                </AlertDescription>
              </Alert>
            ) : null}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function HeatmapCanvas({
  colourBy,
  data,
  mapData,
  mapData_error,
  mapData_loading,
  mapName,
  playbackState,
  renderMode,
  roundFrom,
  roundTo,
  selectedPlayers,
  sideFilter,
}: {
  colourBy: "side" | "player";
  data: MatchPositionsResponse;
  mapData: MapData | null;
  mapData_error: string | null;
  mapData_loading: boolean;
  mapName: string;
  playbackState: PlaybackState | null;
  renderMode: RenderMode;
  roundFrom: number;
  roundTo: number;
  selectedPlayers: Set<string>;
  sideFilter: SideFilter;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const radarRef = useRef<HTMLImageElement | null>(null);
  const [radarLoaded, setRadarLoaded] = useState(false);
  const [radarFailed, setRadarFailed] = useState(false);

  // Load the radar image once per map. We tag the request with a URL so
  // React can detect map changes between matches.
  useEffect(() => {
    const url = apiClient.mapRadarUrl(mapName);
    setRadarLoaded(false);
    setRadarFailed(false);
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      radarRef.current = img;
      setRadarLoaded(true);
    };
    img.onerror = () => {
      radarRef.current = null;
      setRadarFailed(true);
    };
    img.src = url;
    return () => {
      img.onload = null;
      img.onerror = null;
    };
  }, [mapName]);

  // Redraw whenever the inputs change. Throttled implicitly because
  // React only re-renders when one of the deps actually moves.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas == null) return;
    const ctx = canvas.getContext("2d");
    if (ctx == null) return;

    const width = canvas.width;
    const height = canvas.height;
    ctx.clearRect(0, 0, width, height);

    // Background: radar PNG if loaded, otherwise a neutral grid so the
    // user still sees the points.
    if (radarRef.current && radarLoaded) {
      ctx.drawImage(radarRef.current, 0, 0, width, height);
    } else {
      ctx.fillStyle = "#1f1f23";
      ctx.fillRect(0, 0, width, height);
      ctx.strokeStyle = "rgba(255,255,255,0.08)";
      for (let i = 0; i < 10; i++) {
        const offset = (i * width) / 10;
        ctx.beginPath();
        ctx.moveTo(offset, 0);
        ctx.lineTo(offset, height);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(0, offset);
        ctx.lineTo(width, offset);
        ctx.stroke();
      }
    }

    const playerColours = colourMap(data.players);

    if (renderMode === "playback" && playbackState) {
      // Single-round time-scrubbing view: trail line + current marker
      // per selected player, only for events up to the current tick.
      ctx.lineWidth = 1.6;
      ctx.lineJoin = "round";
      for (const player of data.players) {
        const key = playerKey(player) ?? player.external_user_id;
        if (!selectedPlayers.has(key)) continue;
        const colour =
          colourBy === "side"
            ? null
            : playerColours.get(key) ?? "#9ca3af";

        // Filter to the playback round and tick window.
        const trail: PositionPoint[] = [];
        for (const point of player.points) {
          if (point.round !== playbackState.round) continue;
          if (point.tick > playbackState.currentTick) continue;
          if (sideFilter !== "all" && point.side !== sideFilter) continue;
          trail.push(point);
        }
        if (trail.length === 0) continue;

        // Pick the colour for trail (side-coloured by the latest sample).
        const lastPoint = trail[trail.length - 1];
        const trailColour =
          colour ??
          SIDE_COLOURS[lastPoint.side] ??
          SIDE_COLOURS.unknown;

        // Draw faded trail.
        ctx.strokeStyle = withAlpha(trailColour, 0.45);
        ctx.beginPath();
        let started = false;
        for (const point of trail) {
          const [px, py] = worldToPixel(point, mapData, width, height);
          if (!Number.isFinite(px) || !Number.isFinite(py)) continue;
          if (!started) {
            ctx.moveTo(px, py);
            started = true;
          } else {
            ctx.lineTo(px, py);
          }
        }
        if (started) ctx.stroke();

        // Draw current-position marker (hollow + filled).
        const [hx, hy] = worldToPixel(lastPoint, mapData, width, height);
        if (Number.isFinite(hx) && Number.isFinite(hy)) {
          ctx.fillStyle = trailColour;
          ctx.beginPath();
          ctx.arc(hx, hy, 5, 0, Math.PI * 2);
          ctx.fill();
          ctx.strokeStyle = "rgba(255,255,255,0.85)";
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(hx, hy, 5, 0, Math.PI * 2);
          ctx.stroke();
        }
      }
    } else if (renderMode === "lines") {
      // Per-(player, round) polylines. Break the line at round
      // boundaries — between rounds players teleport to spawn, so
      // connecting last-of-round-N to first-of-round-N+1 would draw
      // a meaningless straight line across the map.
      const segments = buildSegments({
        players: data.players,
        roundFrom,
        roundTo,
        selectedPlayers,
        sideFilter,
      });
      ctx.lineWidth = 1.4;
      ctx.lineJoin = "round";
      for (const segment of segments) {
        const colour =
          colourBy === "side"
            ? SIDE_COLOURS[segment.side] ?? SIDE_COLOURS.unknown
            : playerColours.get(playerKey(segment.player) ?? "") ?? "#9ca3af";
        ctx.strokeStyle = withAlpha(colour, 0.55);
        ctx.beginPath();
        let started = false;
        for (const point of segment.points) {
          const [px, py] = worldToPixel(point, mapData, width, height);
          if (!Number.isFinite(px) || !Number.isFinite(py)) continue;
          if (!started) {
            ctx.moveTo(px, py);
            started = true;
          } else {
            ctx.lineTo(px, py);
          }
        }
        if (started) ctx.stroke();
      }
    } else {
      // Default: dot per sample (heatmap-style density).
      const filtered = filterPoints({
        players: data.players,
        roundFrom,
        roundTo,
        selectedPlayers,
        sideFilter,
      });
      for (const { player, point } of filtered) {
        const [px, py] = worldToPixel(point, mapData, width, height);
        if (!Number.isFinite(px) || !Number.isFinite(py)) continue;
        const colour =
          colourBy === "side"
            ? SIDE_COLOURS[point.side] ?? SIDE_COLOURS.unknown
            : playerColours.get(playerKey(player) ?? "") ?? "#9ca3af";
        ctx.fillStyle = withAlpha(colour, 0.5);
        ctx.beginPath();
        ctx.arc(px, py, 2.0, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }, [
    colourBy,
    data,
    mapData,
    playbackState,
    radarLoaded,
    renderMode,
    roundFrom,
    roundTo,
    selectedPlayers,
    sideFilter,
  ]);

  return (
    <div className="relative overflow-hidden rounded-md border border-border bg-card">
      <canvas
        className="block aspect-square w-full"
        height={1024}
        ref={canvasRef}
        width={1024}
      />
      {!radarLoaded && !radarFailed ? (
        <div className="absolute inset-0 grid place-items-center bg-background/70 text-xs text-muted-foreground">
          <span className="flex items-center gap-2">
            <Loader2 className="animate-spin size-3" /> loading radar…
          </span>
        </div>
      ) : null}
      {radarFailed ? (
        <div className="absolute right-2 top-2 rounded bg-amber-500/10 px-2 py-1 text-xs text-amber-300">
          radar image unavailable
        </div>
      ) : null}
      {mapData_loading && mapData == null ? null : null}
      {!mapData && !mapData_loading && !mapData_error ? null : null}
    </div>
  );
}

function PlaybackControls({
  allRounds,
  isPlaying,
  onRoundChange,
  onSeek,
  onSpeedChange,
  onTogglePlay,
  playbackRound,
  playbackSpeed,
  playbackTimeSec,
  roundDurationSec,
}: {
  allRounds: number[];
  isPlaying: boolean;
  onRoundChange: (round: number) => void;
  onSeek: (sec: number) => void;
  onSpeedChange: (speed: number) => void;
  onTogglePlay: () => void;
  playbackRound: number;
  playbackSpeed: number;
  playbackTimeSec: number;
  roundDurationSec: number;
}) {
  const clampedTime = Math.min(playbackTimeSec, roundDurationSec);
  return (
    <div className="grid gap-3 rounded-md border border-border bg-card/40 p-3">
      <ControlBlock label="Round">
        <div className="flex flex-wrap gap-1">
          {allRounds.map((r) => {
            const isActive = r === playbackRound;
            return (
              <button
                aria-pressed={isActive}
                className={cn(
                  "rounded-sm border border-border px-2 py-1 text-xs",
                  isActive
                    ? "bg-accent text-accent-foreground"
                    : "bg-card text-muted-foreground hover:text-foreground",
                )}
                key={r}
                onClick={() => onRoundChange(r)}
                type="button"
              >
                {r}
              </button>
            );
          })}
        </div>
      </ControlBlock>

      <ControlBlock
        label={`Time within round (${clampedTime.toFixed(1)}s / ${roundDurationSec.toFixed(1)}s)`}
      >
        <div className="flex items-center gap-2">
          <Button
            aria-label="Restart"
            onClick={() => onSeek(0)}
            size="sm"
            type="button"
            variant="outline"
          >
            <Rewind className="size-3" />
          </Button>
          <Button
            aria-label={isPlaying ? "Pause" : "Play"}
            onClick={onTogglePlay}
            size="sm"
            type="button"
            variant="outline"
          >
            {isPlaying ? <Pause className="size-3" /> : <Play className="size-3" />}
          </Button>
          <input
            className="flex-1 accent-foreground"
            max={Math.max(roundDurationSec, 1)}
            min={0}
            onChange={(e) => onSeek(Number(e.target.value))}
            step={0.05}
            type="range"
            value={clampedTime}
          />
        </div>
      </ControlBlock>

      <ControlBlock label="Speed">
        <SegmentedToggle
          onChange={onSpeedChange}
          options={[
            { value: 0.5, label: "0.5x" },
            { value: 1, label: "1x" },
            { value: 2, label: "2x" },
            { value: 4, label: "4x" },
          ]}
          value={playbackSpeed}
        />
      </ControlBlock>
    </div>
  );
}

function PlayerToggleList({
  colourBy,
  onToggle,
  players,
  selectedPlayers,
}: {
  colourBy: "side" | "player";
  onToggle: (key: string) => void;
  players: PositionPlayer[];
  selectedPlayers: Set<string>;
}) {
  const colours = colourMap(players);
  return (
    <div className="grid gap-2">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        Players ({selectedPlayers.size}/{players.length})
      </p>
      <ul className="grid max-h-[260px] gap-1 overflow-auto rounded-md border border-border bg-card/40 p-1">
        {players.map((player) => {
          const key = playerKey(player) ?? player.external_user_id;
          const isActive = selectedPlayers.has(key);
          const label =
            player.canonical_name ??
            player.display_name_from_demo ??
            player.external_user_id;
          const team = player.team_name ?? "?";
          const swatch =
            colourBy === "player"
              ? colours.get(key) ?? "#9ca3af"
              : null;
          return (
            <li key={key}>
              <button
                aria-pressed={isActive}
                className={cn(
                  "flex w-full items-center justify-between gap-2 rounded-sm px-2 py-1.5 text-left text-sm transition-colors",
                  isActive
                    ? "bg-accent text-accent-foreground"
                    : "text-muted-foreground hover:text-foreground",
                )}
                onClick={() => onToggle(key)}
                type="button"
              >
                <span className="flex min-w-0 items-center gap-2">
                  {swatch ? (
                    <span
                      className="size-2.5 shrink-0 rounded-full"
                      style={{ backgroundColor: swatch }}
                    />
                  ) : null}
                  {isActive ? <Eye className="size-3.5" /> : <EyeOff className="size-3.5 opacity-50" />}
                  <span className="truncate font-medium">{label}</span>
                </span>
                <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
                  {team}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function ControlBlock({
  children,
  label,
}: {
  children: React.ReactNode;
  label: string;
}) {
  return (
    <div className="grid gap-1.5">
      <Label className="text-xs uppercase tracking-wide text-muted-foreground">
        {label}
      </Label>
      {children}
    </div>
  );
}

function SegmentedToggle<T extends string | number>({
  onChange,
  options,
  value,
}: {
  onChange: (next: T) => void;
  options: { value: T; label: string }[];
  value: T;
}) {
  return (
    <div className="inline-flex w-full rounded-md border border-border bg-card p-1">
      {options.map((opt) => {
        const isActive = opt.value === value;
        return (
          <button
            aria-pressed={isActive}
            className={cn(
              "flex-1 rounded-sm px-2 py-1.5 text-xs font-medium",
              isActive
                ? "bg-accent text-accent-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
            key={String(opt.value)}
            onClick={() => onChange(opt.value)}
            type="button"
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

function RangeSlider({
  label,
  max,
  min,
  onChange,
  value,
}: {
  label: string;
  max: number;
  min: number;
  onChange: (next: number) => void;
  value: number;
}) {
  return (
    <div className="flex items-center gap-2">
      <span className="w-10 text-[10px] uppercase tracking-wide text-muted-foreground">
        {label}
      </span>
      <input
        className="flex-1 accent-foreground"
        max={max}
        min={min}
        onChange={(e) => onChange(Number(e.target.value))}
        step={1}
        type="range"
        value={value}
      />
      <Input
        className="w-16 text-center"
        max={max}
        min={min}
        onChange={(e) => {
          const n = Number(e.target.value);
          if (Number.isFinite(n)) onChange(Math.max(min, Math.min(max, n)));
        }}
        type="number"
        value={value}
      />
    </div>
  );
}

function colourMap(players: PositionPlayer[]): Map<string, string> {
  const out = new Map<string, string>();
  for (let i = 0; i < players.length; i++) {
    const key = playerKey(players[i]);
    if (key) out.set(key, PLAYER_PALETTE[i % PLAYER_PALETTE.length]);
  }
  return out;
}

function playerKey(player: PositionPlayer): string | null {
  return player.account_id ?? player.external_user_id ?? null;
}

function totalPointCount(data: MatchPositionsResponse): number {
  let total = 0;
  for (const player of data.players) total += player.points.length;
  return total;
}

function buildSegments({
  players,
  roundFrom,
  roundTo,
  selectedPlayers,
  sideFilter,
}: {
  players: PositionPlayer[];
  roundFrom: number;
  roundTo: number;
  selectedPlayers: Set<string>;
  sideFilter: SideFilter;
}): {
  player: PositionPlayer;
  round: number | null;
  side: string;
  points: PositionPoint[];
}[] {
  const out: {
    player: PositionPlayer;
    round: number | null;
    side: string;
    points: PositionPoint[];
  }[] = [];
  for (const player of players) {
    const key = playerKey(player) ?? player.external_user_id;
    if (!selectedPlayers.has(key)) continue;
    // Bucket the player's points by (round, side) so a side-switch
    // inside the same round also breaks the trail.
    const buckets = new Map<string, { round: number | null; side: string; points: PositionPoint[] }>();
    for (const point of player.points) {
      if (sideFilter !== "all" && point.side !== sideFilter) continue;
      if (point.round != null && (point.round < roundFrom || point.round > roundTo)) {
        continue;
      }
      const bucketKey = `${point.round ?? "?"}|${point.side}`;
      let bucket = buckets.get(bucketKey);
      if (bucket == null) {
        bucket = { round: point.round, side: point.side, points: [] };
        buckets.set(bucketKey, bucket);
      }
      bucket.points.push(point);
    }
    for (const bucket of buckets.values()) {
      if (bucket.points.length < 2) continue;
      out.push({ player, ...bucket });
    }
  }
  return out;
}

function filterPoints({
  players,
  roundFrom,
  roundTo,
  selectedPlayers,
  sideFilter,
}: {
  players: PositionPlayer[];
  roundFrom: number;
  roundTo: number;
  selectedPlayers: Set<string>;
  sideFilter: SideFilter;
}): { player: PositionPlayer; point: PositionPoint }[] {
  const out: { player: PositionPlayer; point: PositionPoint }[] = [];
  for (const player of players) {
    const key = playerKey(player) ?? player.external_user_id;
    if (!selectedPlayers.has(key)) continue;
    for (const point of player.points) {
      if (sideFilter !== "all" && point.side !== sideFilter) continue;
      if (point.round != null && (point.round < roundFrom || point.round > roundTo)) {
        continue;
      }
      out.push({ player, point });
    }
  }
  return out;
}

function worldToPixel(
  point: PositionPoint,
  mapData: MapData | null,
  width: number,
  height: number,
): [number, number] {
  if (mapData == null) {
    // Fallback: linear map from world units roughly [-2500, 2500] -> canvas.
    const px = ((point.x + 2500) / 5000) * width;
    const py = height - ((point.y + 2500) / 5000) * height;
    return [px, py];
  }
  // awpy MAP_DATA reference resolution is 1024x1024.
  const refSize = 1024;
  const refX = (point.x - mapData.pos_x) / mapData.scale;
  const refY = (mapData.pos_y - point.y) / mapData.scale;
  return [(refX / refSize) * width, (refY / refSize) * height];
}

function withAlpha(hexColour: string, alpha: number): string {
  if (!hexColour.startsWith("#") || hexColour.length !== 7) return hexColour;
  const r = parseInt(hexColour.slice(1, 3), 16);
  const g = parseInt(hexColour.slice(3, 5), 16);
  const b = parseInt(hexColour.slice(5, 7), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}
