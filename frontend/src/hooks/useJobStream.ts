import { useCallback, useEffect, useRef, useState } from "react";
import { apiBaseUrl, apiClient, ApiError } from "@/api/client";
import type { AnalyzeJobStatus, JobStatusResponse } from "@/api/types";

const POLL_INTERVAL_MS = 3000;
const TERMINAL_STATUSES: AnalyzeJobStatus[] = ["done", "failed"];

type JobStreamState = {
  data: JobStatusResponse | null;
  isLoading: boolean;
  error: string | null;
  source: "ws" | "polling" | "initial";
  refetch: () => void;
};

function describeError(cause: unknown): string {
  if (cause instanceof ApiError) {
    const prefix = cause.status > 0 ? `HTTP ${cause.status}` : "Network";
    return `${prefix}: ${cause.message}`;
  }
  if (cause instanceof Error) return cause.message;
  return "Unexpected error.";
}

function eventFrameToJobStatus(
  prev: JobStatusResponse | null,
  frame: {
    job_id: string;
    status: AnalyzeJobStatus;
    metadata: Record<string, unknown>;
    error: string | null;
    started_at: string | null;
    finished_at: string | null;
  },
): JobStatusResponse {
  const md = frame.metadata ?? {};
  return {
    ...(prev ?? {}),
    job_id: frame.job_id,
    status: frame.status,
    current_stage: (md.current_stage as string | null | undefined) ?? null,
    total_demos: (md.total_demos as number | null | undefined) ?? null,
    parsed_demos: (md.parsed_demos as number | null | undefined) ?? null,
    feature_sets: (md.feature_sets as number | null | undefined) ?? null,
    fingerprints: (md.fingerprints as number | null | undefined) ?? null,
    total_urls: (md.total_urls as number | null | undefined) ?? null,
    downloaded_urls: (md.downloaded_urls as number | null | undefined) ?? null,
    error: frame.error,
    started_at: frame.started_at,
    finished_at: frame.finished_at,
    metadata: md,
  };
}

function buildWsUrl(jobId: string): string {
  const base = apiBaseUrl.replace(/^http/, "ws");
  return `${base}/v1/jobs/${encodeURIComponent(jobId)}/events`;
}

export function useJobStream(jobId: string): JobStreamState {
  const [data, setData] = useState<JobStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [source, setSource] = useState<"ws" | "polling" | "initial">("initial");
  const [tick, setTick] = useState(0);
  const dataRef = useRef<JobStatusResponse | null>(null);
  dataRef.current = data;

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    let pollHandle: number | null = null;
    let ws: WebSocket | null = null;
    let wsAlive = false;

    function isTerminal() {
      const status = dataRef.current?.status;
      return status ? TERMINAL_STATUSES.includes(status) : false;
    }

    async function fetchOnce() {
      try {
        const result = await apiClient.getJobStatus(jobId, controller.signal);
        if (cancelled) return;
        setData(result);
        setError(null);
        setIsLoading(false);
      } catch (cause) {
        if (cancelled) return;
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(describeError(cause));
        setIsLoading(false);
      }
    }

    function startPolling() {
      if (pollHandle !== null || cancelled) return;
      setSource("polling");
      pollHandle = window.setInterval(() => {
        if (cancelled || isTerminal()) {
          stopPolling();
          return;
        }
        fetchOnce();
      }, POLL_INTERVAL_MS);
    }

    function stopPolling() {
      if (pollHandle !== null) {
        window.clearInterval(pollHandle);
        pollHandle = null;
      }
    }

    fetchOnce();

    try {
      ws = new WebSocket(buildWsUrl(jobId));
    } catch {
      startPolling();
      return cleanup;
    }

    ws.onopen = () => {
      if (cancelled) return;
      wsAlive = true;
      stopPolling();
      setSource("ws");
    };

    ws.onmessage = (event) => {
      if (cancelled) return;
      try {
        const frame = JSON.parse(typeof event.data === "string" ? event.data : "");
        if (!frame || typeof frame !== "object") return;
        const type = frame.type as string | undefined;
        if (type === "heartbeat") return;
        if (type === "error") {
          setError(typeof frame.message === "string" ? frame.message : "stream error");
          return;
        }
        if (type === "job.snapshot" || type === "job.update") {
          setData((prev) => eventFrameToJobStatus(prev, frame));
          setError(null);
          setIsLoading(false);
        }
      } catch {
        // bad frame — ignore
      }
    };

    ws.onerror = () => {
      if (cancelled) return;
      // Browser fires onerror on connect failure; fall back to polling.
      if (!wsAlive) startPolling();
    };

    ws.onclose = () => {
      if (cancelled) return;
      wsAlive = false;
      // Only fall back if we weren't already terminal.
      if (!isTerminal()) startPolling();
    };

    function cleanup() {
      cancelled = true;
      controller.abort();
      stopPolling();
      if (ws) {
        try {
          ws.close();
        } catch {
          // ignore
        }
      }
    }

    return cleanup;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, tick]);

  const refetch = useCallback(() => setTick((value) => value + 1), []);

  return { data, isLoading, error, source, refetch };
}
