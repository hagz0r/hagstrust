import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import {
  CircleAlert,
  Download,
  Link as LinkIcon,
  Loader2,
  RefreshCw,
  Upload,
  Users,
  X,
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
import { ErrorState, EmptyState } from "@/components/ui/states";
import { apiClient } from "@/api/client";
import type {
  AnalyzeJobStatus,
  Game,
  JobStatusResponse,
  PlayerItem,
  UploadProgress,
} from "@/api/types";
import { useApiResource, useLazyAction } from "@/hooks/useApiResource";
import { useJobStream } from "@/hooks/useJobStream";
import { cn } from "@/lib/utils";

export function AnalyzePage() {
  const [jobId, setJobId] = useState<string | null>(null);
  const [selectedGameKey, setSelectedGameKey] = useState<string | null>(null);
  const games = useApiResource((signal) => apiClient.listGames(signal), []);

  const gameList = games.data?.games ?? [];

  // Pin a default game once the catalogue loads.
  useEffect(() => {
    if (selectedGameKey === null && gameList.length > 0) {
      setSelectedGameKey(gameList[0].game_key);
    }
  }, [gameList, selectedGameKey]);

  const selectedGame =
    gameList.find((game) => game.game_key === selectedGameKey) ?? null;

  if (games.isLoading && games.data === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Analyze CS2 demos</CardTitle>
        </CardHeader>
        <CardContent>
          <Skeleton className="h-4 w-1/3" />
        </CardContent>
      </Card>
    );
  }

  if (games.error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Analyze</CardTitle>
        </CardHeader>
        <CardContent>
          <ErrorState
            message={games.error}
            onRetry={games.refetch}
            title="Could not load supported games"
          />
        </CardContent>
      </Card>
    );
  }

  if (gameList.length === 0 || !selectedGame) {
    return (
      <Card>
        <CardContent className="pt-6">
          <EmptyState
            description="Register an adapter on the backend to enable demo analysis."
            title="No games registered"
          />
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="grid gap-6">
      <UploadCard
        games={gameList}
        hasActiveJob={jobId !== null}
        onJobCreated={setJobId}
        onReset={() => setJobId(null)}
        onSelectGame={setSelectedGameKey}
        selectedGame={selectedGame}
      />
      <UrlCard
        hasActiveJob={jobId !== null}
        onJobCreated={setJobId}
        selectedGame={selectedGame}
      />
      {jobId ? (
        <JobBoard key={jobId} jobId={jobId} game={selectedGame} />
      ) : null}
    </div>
  );
}

function UrlCard({
  selectedGame,
  onJobCreated,
  hasActiveJob,
}: {
  selectedGame: Game;
  onJobCreated: (jobId: string) => void;
  hasActiveJob: boolean;
}) {
  const [rawUrls, setRawUrls] = useState("");
  const submit = useLazyAction(
    (args: { urls: string[]; game_key: string }, signal) =>
      apiClient.createAnalyzeJobFromUrls(
        { urls: args.urls, game_key: args.game_key },
        signal,
      ),
  );

  const urls = useMemo(
    () =>
      rawUrls
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter((line) => line.length > 0),
    [rawUrls],
  );

  async function handleSubmit() {
    if (urls.length === 0) return;
    const result = await submit.run({ urls, game_key: selectedGame.game_key });
    if (result?.job_id) {
      onJobCreated(result.job_id);
      setRawUrls("");
    }
  }

  const disabled = urls.length === 0 || submit.state.isLoading;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <LinkIcon size={18} />
          Analyze from URLs
        </CardTitle>
        <CardDescription>
          Paste one demo URL per line. Hagstrust downloads + extracts the
          archive server-side (supports .dem / .dem.gz / .zip / .rar), then runs
          the analyze pipeline. HLTV match pages expose the demo link as
          <code className="ml-1 text-foreground">/download/demo/&lt;id&gt;</code>.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <div className="grid gap-1.5">
          <Label
            className="text-xs uppercase tracking-wide text-muted-foreground"
            htmlFor="demo-urls"
          >
            Demo URLs ({urls.length})
          </Label>
          <textarea
            className="min-h-[120px] w-full resize-y rounded-md border border-border bg-card px-3 py-2 font-mono text-xs text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-1 focus:ring-foreground/30"
            id="demo-urls"
            onChange={(event) => setRawUrls(event.target.value)}
            placeholder={"https://www.hltv.org/download/demo/100123\nhttps://www.hltv.org/download/demo/100124"}
            value={rawUrls}
          />
        </div>

        {submit.state.error ? (
          <Alert variant="destructive">
            <CircleAlert />
            <AlertTitle>Submit failed</AlertTitle>
            <AlertDescription>{submit.state.error}</AlertDescription>
          </Alert>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
          <p className="text-xs text-muted-foreground">
            {hasActiveJob
              ? "An analyze run is already in progress below."
              : "After submit, a job appears below with downloading + parsing progress."}
          </p>
          <Button
            disabled={disabled}
            onClick={handleSubmit}
            size="sm"
            type="button"
          >
            {submit.state.isLoading ? (
              <Loader2 className="animate-spin" />
            ) : (
              <Download />
            )}
            {submit.state.isLoading
              ? "Submittingâ€¦"
              : urls.length === 0
                ? "Paste URLs first"
                : `Download + analyze ${urls.length} URL${urls.length === 1 ? "" : "s"}`}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function UploadCard({
  games,
  selectedGame,
  onSelectGame,
  onJobCreated,
  onReset,
  hasActiveJob,
}: {
  games: Game[];
  selectedGame: Game;
  onSelectGame: (gameKey: string) => void;
  onJobCreated: (jobId: string) => void;
  onReset: () => void;
  hasActiveJob: boolean;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<UploadProgress | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const upload = useLazyAction(
    (args: { files: File[]; game_key: string }, signal) =>
      apiClient.createAnalyzeJob(args.files, {
        game_key: args.game_key,
        onProgress: setUploadProgress,
        signal,
      }),
  );

  const acceptedExtensions = useMemo(
    () => selectedGame.accepted_extensions.map((ext) => ext.toLowerCase()),
    [selectedGame],
  );

  // Drop files staged for a different game when the selection switches.
  useEffect(() => {
    setFiles((prev) =>
      prev.filter((file) =>
        acceptedExtensions.some((ext) => file.name.toLowerCase().endsWith(ext)),
      ),
    );
  }, [acceptedExtensions]);

  function appendFiles(incoming: FileList | File[]) {
    const accepted = Array.from(incoming).filter((file) =>
      acceptedExtensions.some((ext) => file.name.toLowerCase().endsWith(ext)),
    );
    if (accepted.length === 0) return;
    setFiles((prev) => {
      const seen = new Set(prev.map((file) => `${file.name}:${file.size}`));
      const next = [...prev];
      for (const file of accepted) {
        const key = `${file.name}:${file.size}`;
        if (!seen.has(key)) {
          seen.add(key);
          next.push(file);
        }
      }
      return next;
    });
  }

  function removeFile(index: number) {
    setFiles((prev) => prev.filter((_, i) => i !== index));
  }

  async function handleSubmit() {
    if (files.length === 0) return;
    setUploadProgress({ loaded: 0, total: files.reduce((s, f) => s + f.size, 0) });
    const result = await upload.run({ files, game_key: selectedGame.game_key });
    setUploadProgress(null);
    if (result?.job_id) {
      onJobCreated(result.job_id);
      setFiles([]);
    }
  }

  function handleNewSession() {
    upload.reset();
    setFiles([]);
    setUploadProgress(null);
    onReset();
  }

  function onDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(true);
  }
  function onDragLeave(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
  }
  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
    if (event.dataTransfer.files) appendFiles(event.dataTransfer.files);
  }

  const submitDisabled = files.length === 0 || upload.state.isLoading;
  const totalBytes = files.reduce((sum, file) => sum + file.size, 0);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Analyze {selectedGame.display_name}</CardTitle>
        <CardDescription>
          Drop one or more{" "}
          {acceptedExtensions.length > 0 ? (
            <code className="text-foreground">{acceptedExtensions.join(" / ")}</code>
          ) : (
            <code className="text-foreground">artifact</code>
          )}{" "}
          files. Hagstrust parses each artifact and stores match metadata for
          inspection on the heatmap and embedding pages.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        {games.length > 1 ? (
          <GameSelector
            games={games}
            disabled={hasActiveJob || upload.state.isLoading}
            onSelect={onSelectGame}
            selectedGameKey={selectedGame.game_key}
          />
        ) : null}

        <div
          aria-label="Artifact upload dropzone"
          className={cn(
            "rounded-lg border border-dashed border-border bg-card/40 px-6 py-10 text-center transition-colors",
            dragActive && "border-foreground bg-accent/40",
          )}
          onDragLeave={onDragLeave}
          onDragOver={onDragOver}
          onDrop={onDrop}
        >
          <Upload className="mx-auto size-8 text-muted-foreground" />
          <p className="mt-3 text-sm font-medium text-foreground">
            Drop {acceptedExtensions.join(" / ") || "artifact"} files here, or
          </p>
          <Button
            className="mt-2"
            onClick={() => inputRef.current?.click()}
            size="sm"
            type="button"
            variant="outline"
          >
            browse files
          </Button>
          <p className="mt-3 text-xs text-muted-foreground">
            Files larger than 1 GB are accepted; parsing time depends on the adapter.
          </p>
          <input
            accept={acceptedExtensions.join(",")}
            className="hidden"
            multiple
            onChange={(event) => {
              if (event.target.files) appendFiles(event.target.files);
              event.target.value = "";
            }}
            ref={inputRef}
            type="file"
          />
        </div>

        {files.length > 0 ? (
          <div className="grid gap-2">
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Selected ({files.length}, {formatBytes(totalBytes)})
            </p>
            <ul className="grid gap-1.5">
              {files.map((file, index) => (
                <li
                  className="flex items-center justify-between gap-3 rounded-md border border-border bg-card px-3 py-2 text-sm"
                  key={`${file.name}:${file.size}`}
                >
                  <span className="truncate font-medium">{file.name}</span>
                  <span className="text-xs text-muted-foreground">
                    {formatBytes(file.size)}
                  </span>
                  <Button
                    aria-label={`Remove ${file.name}`}
                    onClick={() => removeFile(index)}
                    size="sm"
                    type="button"
                    variant="ghost"
                  >
                    <X className="size-3.5" />
                  </Button>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {upload.state.isLoading && uploadProgress ? (
          <UploadProgressBar progress={uploadProgress} />
        ) : null}

        {upload.state.error ? (
          <Alert variant="destructive">
            <CircleAlert />
            <AlertTitle>Upload failed</AlertTitle>
            <AlertDescription>{upload.state.error}</AlertDescription>
          </Alert>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
          <p className="text-xs text-muted-foreground">
            {hasActiveJob
              ? "An analyze run is in progress below. Start a new one to replace it."
              : "After upload, the job will appear below with live progress."}
          </p>
          <div className="flex items-center gap-2">
            {hasActiveJob ? (
              <Button onClick={handleNewSession} size="sm" type="button" variant="outline">
                New session
              </Button>
            ) : null}
            <Button
              disabled={submitDisabled}
              onClick={handleSubmit}
              size="sm"
              type="button"
            >
              {upload.state.isLoading ? <Loader2 className="animate-spin" /> : <Upload />}
              {upload.state.isLoading
                ? "Uploadingâ€¦"
                : files.length === 0
                  ? "Pick files first"
                  : `Analyze ${files.length} demo${files.length === 1 ? "" : "s"}`}
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function JobBoard({ jobId, game }: { jobId: string; game: Game }) {
  const job = useJobStream(jobId);
  const isDone = job.data?.status === "done";

  return (
    <div className="grid gap-6">
      <JobProgressCard
        error={job.error}
        isLoading={job.isLoading && job.data === null}
        job={job.data}
        jobId={jobId}
        onRefresh={job.refetch}
        source={job.source}
      />
      {isDone ? <PlayerWorkspace game={game} jobId={jobId} /> : null}
    </div>
  );
}

function JobProgressCard({
  error,
  isLoading,
  job,
  jobId,
  onRefresh,
  source,
}: {
  error: string | null;
  isLoading: boolean;
  job: JobStatusResponse | null;
  jobId: string;
  onRefresh: () => void;
  source: "ws" | "polling" | "initial";
}) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div>
          <CardTitle className="flex items-center gap-2">
            Analyze job
            {job ? <StatusBadge status={job.status} /> : null}
          </CardTitle>
          <CardDescription className="break-all">
            <code className="text-foreground">{jobId}</code>
          </CardDescription>
        </div>
        <div className="flex items-center gap-2">
          <SourceBadge source={source} />
          <Button
            disabled={isLoading}
            onClick={onRefresh}
            size="sm"
            type="button"
            variant="outline"
          >
            <RefreshCw className={isLoading ? "animate-spin" : undefined} />
            Refresh
          </Button>
        </div>
      </CardHeader>
      <CardContent className="grid gap-4">
        {error ? (
          <ErrorState
            message={error}
            onRetry={onRefresh}
            title="Cannot read job status"
          />
        ) : null}
        {!error && isLoading ? <Skeleton className="h-4 w-1/3" /> : null}
        {job ? (
          <div className="grid gap-4">
            <ParseProgressBar job={job} />
            <div className="grid gap-2 md:grid-cols-4">
              <Stat label="Stage" value={job.current_stage ?? "â€”"} />
              <Stat label="Demos" value={job.total_demos ?? 0} />
              <Stat label="Feature sets" value={job.feature_sets ?? 0} />
              <Stat label="Fingerprints" value={job.fingerprints ?? 0} />
            </div>
            {job.error ? (
              <Alert variant="destructive">
                <CircleAlert />
                <AlertTitle>Pipeline error</AlertTitle>
                <AlertDescription className="break-words">
                  {job.error}
                </AlertDescription>
              </Alert>
            ) : null}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function ParseProgressBar({ job }: { job: JobStatusResponse }) {
  if (job.status === "done" || job.status === "failed") return null;

  if (job.status === "downloading") {
    const totalUrls = job.total_urls ?? 0;
    if (totalUrls <= 0) return null;
    const downloaded = job.downloaded_urls ?? 0;
    const ratio = Math.max(0, Math.min(1, downloaded / totalUrls));
    const pct = Math.round(ratio * 100);
    return (
      <div className="grid gap-1.5">
        <div className="flex justify-between text-xs">
          <span className="text-muted-foreground">
            Downloading + extracting archive {Math.min(downloaded + 1, totalUrls)} of {totalUrls}â€¦
          </span>
          <span className="tabular-nums">{downloaded}/{totalUrls}</span>
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-muted">
          <div
            className="h-full bg-sky-400 transition-[width] duration-300 animate-pulse"
            style={{ width: `${pct}%` }}
          />
        </div>
      </div>
    );
  }

  const total = job.total_demos ?? 0;
  if (total <= 0) return null;
  const parsed = job.parsed_demos ?? 0;
  const isParsing = job.status === "parsing";
  const ratio = isParsing
    ? Math.max(0, Math.min(1, parsed / total))
    : 1;
  const pct = Math.round(ratio * 100);
  const label =
    job.status === "persisting"
      ? `Persisting to Postgres + Qdrantâ€¦`
      : `Parsing demo ${Math.min(parsed + 1, total)} of ${total}â€¦`;
  return (
    <div className="grid gap-1.5">
      <div className="flex justify-between text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="tabular-nums">
          {parsed}/{total}
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-muted">
        <div
          className={cn(
            "h-full transition-[width] duration-300",
            job.status === "persisting" ? "bg-amber-400" : "bg-foreground",
            job.status === "persisting" && "animate-pulse",
          )}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function SourceBadge({ source }: { source: "ws" | "polling" | "initial" }) {
  if (source === "initial") return null;
  return (
    <Badge variant={source === "ws" ? "success" : "muted"}>
      {source === "ws" ? "live stream" : "polling"}
    </Badge>
  );
}

function PlayerWorkspace({ jobId }: { game: Game; jobId: string }) {
  const players = useApiResource(
    (signal) => apiClient.getJobPlayers(jobId, signal),
    [jobId],
  );

  const list = players.data?.players ?? [];
  const [filter, setFilter] = useState("");
  const [selectedAccountId, setSelectedAccountId] = useState<string | null>(null);

  const filtered = useMemo(() => {
    if (!filter.trim()) return list;
    const needle = filter.trim().toLowerCase();
    return list.filter(
      (player) =>
        player.canonical_name?.toLowerCase().includes(needle) ||
        player.external_user_id.toLowerCase().includes(needle),
    );
  }, [filter, list]);

  if (players.isLoading && players.data === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Players</CardTitle>
        </CardHeader>
        <CardContent>
          <Skeleton className="h-4 w-1/3" />
        </CardContent>
      </Card>
    );
  }

  if (players.error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Players</CardTitle>
        </CardHeader>
        <CardContent>
          <ErrorState
            message={players.error}
            onRetry={players.refetch}
            title="Could not load players"
          />
        </CardContent>
      </Card>
    );
  }

  if (list.length === 0) {
    return (
      <Card>
        <CardContent className="pt-6">
          <EmptyState
            description="The job finished but produced no participants."
            title="No players"
          />
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Users size={18} />
          Players in this job
        </CardTitle>
        <CardDescription>
          For cross-match identity, open the Embedding Atlas or Neighbor Explorer.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        <Input
          onChange={(event) => setFilter(event.target.value)}
          placeholder={`Filter ${list.length} players…`}
          value={filter}
        />
        <ul className="max-h-[420px] overflow-auto rounded-md border border-border bg-card/40">
          {filtered.length === 0 ? (
            <li className="px-3 py-6 text-center text-xs text-muted-foreground">
              No matches.
            </li>
          ) : (
            filtered.map((player) => (
              <PlayerRow
                isActive={player.account_id === selectedAccountId}
                key={player.account_id}
                onSelect={() => setSelectedAccountId(player.account_id)}
                player={player}
              />
            ))
          )}
        </ul>
      </CardContent>
    </Card>
  );
}

function PlayerRow({
  player,
  isActive,
  onSelect,
}: {
  player: PlayerItem;
  isActive: boolean;
  onSelect: () => void;
}) {
  const label = player.canonical_name ?? player.external_user_id;
  return (
    <li>
      <button
        aria-current={isActive ? "true" : undefined}
        className={cn(
          "flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm transition-colors",
          "hover:bg-accent",
          isActive && "bg-accent text-accent-foreground",
        )}
        onClick={onSelect}
        type="button"
      >
        <div className="min-w-0">
          <div className="truncate font-medium">{label}</div>
          <div className="truncate text-xs text-muted-foreground">
            {player.external_user_id}
          </div>
        </div>
        <Badge variant="muted">
          {player.matches.length} {player.matches.length === 1 ? "match" : "matches"}
        </Badge>
      </button>
    </li>
  );
}


function StatusBadge({ status }: { status: AnalyzeJobStatus }) {
  const variant =
    status === "done"
      ? "success"
      : status === "failed"
        ? "destructive"
        : status === "pending"
          ? "muted"
          : "warning";
  return (
    <Badge className="capitalize" variant={variant}>
      {status === "parsing" || status === "persisting" || status === "downloading" ? (
        <Loader2 className="mr-1 size-3 animate-spin" />
      ) : null}
      {status}
    </Badge>
  );
}

function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-md border border-border bg-card/40 px-3 py-2">
      <p className="text-xs uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="mt-1 text-base font-semibold tabular-nums">{value}</p>
    </div>
  );
}

function GameSelector({
  games,
  selectedGameKey,
  onSelect,
  disabled,
}: {
  games: Game[];
  selectedGameKey: string;
  onSelect: (gameKey: string) => void;
  disabled?: boolean;
}) {
  return (
    <div className="grid gap-1.5">
      <Label className="text-xs uppercase tracking-wide text-muted-foreground">Game</Label>
      <div className="inline-flex flex-wrap gap-1 rounded-md border border-border bg-card p-1">
        {games.map((game) => {
          const isActive = game.game_key === selectedGameKey;
          return (
            <button
              aria-pressed={isActive}
              className={cn(
                "rounded-sm px-3 py-1.5 text-xs font-medium",
                isActive
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:text-foreground",
                disabled && "opacity-60 cursor-not-allowed",
              )}
              disabled={disabled}
              key={game.game_key}
              onClick={() => onSelect(game.game_key)}
              type="button"
            >
              {game.display_name}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function UploadProgressBar({ progress }: { progress: UploadProgress }) {
  const total = progress.total > 0 ? progress.total : 1;
  const ratio = Math.max(0, Math.min(1, progress.loaded / total));
  const pct = Math.round(ratio * 100);
  return (
    <div className="grid gap-1.5">
      <div className="flex justify-between text-xs">
        <span className="text-muted-foreground">
          Uploadingâ€¦ {formatBytes(progress.loaded)} / {formatBytes(progress.total)}
        </span>
        <span className="tabular-nums">{pct}%</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-muted">
        <div
          className="h-full bg-foreground transition-[width] duration-150"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}
