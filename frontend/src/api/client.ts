import type {
  AccountKeyInput,
  AdapterListingResponse,
  AnalyzeFromUrlsRequest,
  AnalyzeJobCreatedResponse,
  AnalyzeJobUploadOptions,
  ApiClient,
  AtlasResponse,
  AuditInfo,
  AuditRequest,
  AuditResponse,
  IdentifiableMatchesResponse,
  IdentifyMatchResponse,
  BatchStatusResponse,
  FeedbackSubmitRequest,
  FeedbackSubmitResponse,
  GamesListResponse,
  HealthResponse,
  JobPlayersResponse,
  JobStatusResponse,
  LinkedCandidatesResponse,
  MapData,
  MatchListResponse,
  MatchPositionsResponse,
  NeighborsResponse,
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

    listGames: (signal) =>
      request<GamesListResponse>(baseUrl, "/v1/games", { method: "GET" }, signal),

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

    createAnalyzeJob: (files: File[], options?: AnalyzeJobUploadOptions) =>
      uploadAnalyzeJob(baseUrl, files, options),

    createAnalyzeJobFromUrls: (payload: AnalyzeFromUrlsRequest, signal) =>
      request<AnalyzeJobCreatedResponse>(
        baseUrl,
        "/v1/jobs/analyze-from-urls",
        { method: "POST", body: JSON.stringify(payload) },
        signal,
      ),

    listMatches: (signal) =>
      request<MatchListResponse>(baseUrl, "/v1/matches", { method: "GET" }, signal),

    getMatchPositions: (matchId: string, signal) =>
      request<MatchPositionsResponse>(
        baseUrl,
        `/v1/matches/${encodeSegment(matchId)}/positions`,
        { method: "GET" },
        signal,
      ),

    getMapData: (mapName: string, signal) =>
      request<MapData>(
        baseUrl,
        `/v1/maps/${encodeSegment(mapName)}/data`,
        { method: "GET" },
        signal,
      ),

    mapRadarUrl: (mapName: string) =>
      `${baseUrl}/v1/maps/${encodeSegment(mapName)}/radar.png`,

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

    getMlAtlas: (signal) =>
      request<AtlasResponse>(baseUrl, "/v1/ml/atlas", { method: "GET" }, signal),

    getMlNeighbors: ({ steamid, match_id, k }, signal) => {
      const path = `/v1/ml/neighbors${buildQuery({ steamid, match_id, k })}`;
      return request<NeighborsResponse>(baseUrl, path, { method: "GET" }, signal);
    },

    getMlAuditInfo: (signal) =>
      request<AuditInfo>(baseUrl, "/v1/ml/audit/info", { method: "GET" }, signal),

    runMlAudit: (payload, signal) =>
      request<AuditResponse>(
        baseUrl,
        "/v1/ml/audit",
        { method: "POST", body: JSON.stringify(payload) },
        signal,
      ),

    listIdentifiableMatches: (signal) =>
      request<IdentifiableMatchesResponse>(
        baseUrl,
        "/v1/ml/identify/matches",
        { method: "GET" },
        signal,
      ),

    identifyMatch: ({ match_id, k }, signal) =>
      request<IdentifyMatchResponse>(
        baseUrl,
        `/v1/ml/identify/${encodeSegment(match_id)}${buildQuery({ k })}`,
        { method: "GET" },
        signal,
      ),
  };
}

function uploadAnalyzeJob(
  baseUrl: string,
  files: File[],
  options?: AnalyzeJobUploadOptions,
): Promise<AnalyzeJobCreatedResponse> {
  const formData = new FormData();
  for (const file of files) formData.append("files", file, file.name);
  if (options?.game_key) formData.append("game_key", options.game_key);
  const url = `${baseUrl}/v1/jobs/analyze`;

  return new Promise<AnalyzeJobCreatedResponse>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.responseType = "text";
    xhr.setRequestHeader("Accept", "application/json");

    if (options?.onProgress) {
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && options.onProgress) {
          options.onProgress({ loaded: event.loaded, total: event.total });
        }
      };
    }

    xhr.onload = () => {
      const text = xhr.responseText;
      const payload: unknown = text.length > 0 ? safeJson(text) : null;
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(payload as AnalyzeJobCreatedResponse);
        return;
      }
      const detail = extractDetail(payload) ?? xhr.statusText;
      reject(new ApiError(xhr.status, detail, payload));
    };

    xhr.onerror = () => {
      reject(new ApiError(0, `Cannot reach API at ${baseUrl}. Is the backend running?`));
    };

    xhr.onabort = () => {
      reject(new DOMException("Upload aborted", "AbortError"));
    };

    if (options?.signal) {
      if (options.signal.aborted) {
        xhr.abort();
        return;
      }
      options.signal.addEventListener("abort", () => xhr.abort(), { once: true });
    }

    xhr.send(formData);
  });
}

export const apiBaseUrl = resolveBaseUrl();
export const apiClient: ApiClient = createApiClient();
