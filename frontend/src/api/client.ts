import type {
  ApiClient,
  AtlasResponse,
  AuditInfo,
  AuditRequest,
  AuditResponse,
  CurrentUser,
  HealthResponse,
  IdentifiableMatchesResponse,
  IdentifyMatchResponse,
  NeighborsResponse,
  PlayerListResponse,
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
      // Send the session cookie on cross-origin requests (5173 → 8000).
      // Backend cookie is SameSite=Lax; browsers permit this for same-host
      // different-port on loopback. If served behind a real domain later,
      // switch the cookie to SameSite=None; Secure and use HTTPS on both ends.
      credentials: "include",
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

    getCurrentUser: (signal) =>
      request<CurrentUser>(baseUrl, "/v1/auth/me", { method: "GET" }, signal),

    logout: async (signal) => {
      await request<unknown>(baseUrl, "/v1/auth/logout", { method: "POST" }, signal);
    },

    loginUrl: (next?: string) => {
      const base = `${baseUrl}/v1/auth/google/login`;
      return next ? `${base}?next=${encodeURIComponent(next)}` : base;
    },

    getMlAtlas: (signal) =>
      request<AtlasResponse>(baseUrl, "/v1/ml/atlas", { method: "GET" }, signal),

    listMlPlayers: (signal) =>
      request<PlayerListResponse>(baseUrl, "/v1/ml/players", { method: "GET" }, signal),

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

export const apiBaseUrl = resolveBaseUrl();
export const apiClient: ApiClient = createApiClient();
