import type {
  AccountKeyInput,
  AdapterListingResponse,
  AnalyzeJobCreatedResponse,
  ApiClient,
  BatchStatusResponse,
  FeedbackSubmitRequest,
  FeedbackSubmitResponse,
  HealthResponse,
  JobPlayersResponse,
  JobStatusResponse,
  LinkedCandidatesResponse,
  SimilaritySearchRequest,
  SimilaritySearchResponse,
} from "./types";

const DEFAULT_BASE_URL = "http://127.0.0.1:8000";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function resolveBaseUrl(): string {
  const fromEnv = import.meta.env.VITE_API_BASE_URL;
  const raw = typeof fromEnv === "string" && fromEnv.length > 0 ? fromEnv : DEFAULT_BASE_URL;
  return raw.replace(/\/+$/, "");
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const entries = Object.entries(params).filter(
    (entry): entry is [string, string | number] =>
      entry[1] !== undefined && entry[1] !== "",
  );
  if (entries.length === 0) return "";
  const search = new URLSearchParams();
  for (const [key, value] of entries) search.set(key, String(value));
  return `?${search.toString()}`;
}

function encodeSegment(value: string): string {
  return encodeURIComponent(value.trim());
}

async function request<T>(
  baseUrl: string,
  path: string,
  init: RequestInit,
  signal?: AbortSignal,
): Promise<T> {
  const sendsJsonBody = typeof init.body === "string";
  let response: Response;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...init,
      signal,
      headers: {
        Accept: "application/json",
        ...(sendsJsonBody ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError(
      0,
      `Cannot reach API at ${baseUrl}. Is the backend running?`,
      cause,
    );
  }

  const text = await response.text();
  const payload: unknown = text.length > 0 ? safeJson(text) : null;

  if (!response.ok) {
    const detail = extractDetail(payload) ?? response.statusText;
    throw new ApiError(response.status, detail, payload);
  }

  return payload as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function extractDetail(payload: unknown): string | null {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d) => JSON.stringify(d)).join("; ");
  }
  return null;
}

export function createApiClient(baseUrl: string = resolveBaseUrl()): ApiClient {
  return {
    health: (signal) => request<HealthResponse>(baseUrl, "/v1/health", { method: "GET" }, signal),

    listAdapters: (signal) =>
      request<AdapterListingResponse>(baseUrl, "/v1/adapters", { method: "GET" }, signal),

    getBatchStatus: ({ tenant_id, batch_external_id, game_key, platform_key }, signal) => {
      const path =
        `/v1/batches/${encodeSegment(tenant_id)}/${encodeSegment(batch_external_id)}/status` +
        buildQuery({ game_key, platform_key });
      return request<BatchStatusResponse>(baseUrl, path, { method: "GET" }, signal);
    },

    listLinkedCandidates: ({ tenant_id, game_key, platform_key, external_user_id, limit }, signal) => {
      const path =
        `/v1/accounts/${encodeSegment(tenant_id)}/${encodeSegment(game_key)}` +
        `/${encodeSegment(platform_key)}/${encodeSegment(external_user_id)}/linked-candidates` +
        buildQuery({ limit });
      return request<LinkedCandidatesResponse>(baseUrl, path, { method: "GET" }, signal);
    },

    submitFeedback: (payload: FeedbackSubmitRequest, signal) =>
      request<FeedbackSubmitResponse>(
        baseUrl,
        "/v1/feedback/link",
        { method: "POST", body: JSON.stringify(payload) },
        signal,
      ),

    createAnalyzeJob: (files: File[], signal) => {
      const formData = new FormData();
      for (const file of files) formData.append("files", file, file.name);
      return request<AnalyzeJobCreatedResponse>(
        baseUrl,
        "/v1/jobs/analyze",
        { method: "POST", body: formData },
        signal,
      );
    },

    getJobStatus: (jobId: string, signal) =>
      request<JobStatusResponse>(
        baseUrl,
        `/v1/jobs/${encodeSegment(jobId)}`,
        { method: "GET" },
        signal,
      ),

    getJobPlayers: (jobId: string, signal) =>
      request<JobPlayersResponse>(
        baseUrl,
        `/v1/jobs/${encodeSegment(jobId)}/players`,
        { method: "GET" },
        signal,
      ),

    searchSimilar: (payload: SimilaritySearchRequest, signal) =>
      request<SimilaritySearchResponse>(
        baseUrl,
        "/v1/similarity/search",
        { method: "POST", body: JSON.stringify(payload) },
        signal,
      ),
  };
}

export const apiBaseUrl = resolveBaseUrl();
export const apiClient: ApiClient = createApiClient();
