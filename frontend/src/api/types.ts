export type HealthResponse = { status: string };

export type CurrentUser = {
  email: string;
  name: string;
  picture: string;
};

export type AtlasPoint = {
  steamid: string;
  match_id: string;
  x: number;
  y: number;
  n_segments: number;
  nickname?: string | null;
  matchup?: string | null;
  map?: string | null;
};

export type AtlasResponse = {
  version: number;
  checkpoint: string;
  embedding_dim: number;
  n_points: number;
  n_players: number;
  n_matches: number;
  has_nicknames?: boolean;
  maps?: string[];
  matchups?: string[];
  umap_config: {
    n_neighbors: number;
    min_dist: number;
    metric: string;
    random_state: number;
  };
  points: AtlasPoint[];
};

export type Neighbor = {
  steamid: string;
  match_id: string;
  similarity: number;
  is_hit: boolean;
  nickname?: string | null;
  matchup?: string | null;
  map?: string | null;
};

export type NeighborsResponse = {
  query: {
    steamid: string;
    match_id: string;
    nickname?: string | null;
    matchup?: string | null;
    map?: string | null;
  };
  k: number;
  same_player_in_atlas: number;
  neighbors: Neighbor[];
  cluster?: {
    intra_player_avg_cosine: number | null;
    nearest_other_avg_cosine: number | null;
    separation: number | null;
    n_same_player_used: number;
  };
};

export type PlayerListEntry = {
  steamid: string;
  nickname: string | null;
  aliases: string[] | null;
  n_matches: number;
};

export type PlayerListResponse = {
  players: PlayerListEntry[];
  count: number;
};

export type AuditInfo = {
  channel_names: string[];
  canonical_recall_at_5: number;
  split: string;
};

export type AuditRequest = {
  channels_keep: number[];
  magnitude_removed: boolean;
  ks?: number[];
};

export type AuditResponse = {
  channels_kept: string[];
  channels_zeroed: string[];
  magnitude_removed: boolean;
  n_queries: number;
  n_pool_entries: number;
  recall: Record<string, number>;
};

export type IdentifiableMatch = {
  match_id: string;
  n_players: number;
};

export type IdentifiableMatchesResponse = {
  matches: IdentifiableMatch[];
  count: number;
};

export type RoundPrediction = {
  steamid: string;
  match_id: string;
  similarity: number;
  is_hit: boolean;
};

export type RoundIdentity = {
  steamid: string;
  round_num: number;
  top1_hit: boolean;
  predictions: RoundPrediction[];
};

export type PerPlayerStat = {
  steamid: string;
  n_rounds: number;
  top1_correct: number;
  accuracy: number;
};

export type IdentifyMatchResponse = {
  match_id: string;
  k: number;
  n_rounds: number;
  n_players: number;
  overall_top1_accuracy: number;
  per_player: PerPlayerStat[];
  rounds: RoundIdentity[];
};

export type ApiClient = {
  health(signal?: AbortSignal): Promise<HealthResponse>;

  /** GET /v1/auth/me — throws ApiError(401) when not authenticated */
  getCurrentUser(signal?: AbortSignal): Promise<CurrentUser>;
  /** POST /v1/auth/logout */
  logout(signal?: AbortSignal): Promise<void>;
  /** Absolute URL for the Google OAuth start endpoint (use as <a href>). */
  loginUrl(next?: string): string;

  getMlAtlas(signal?: AbortSignal): Promise<AtlasResponse>;
  listMlPlayers(signal?: AbortSignal): Promise<PlayerListResponse>;
  getMlNeighbors(
    params: { steamid: string; match_id: string; k?: number },
    signal?: AbortSignal,
  ): Promise<NeighborsResponse>;
  getMlAuditInfo(signal?: AbortSignal): Promise<AuditInfo>;
  runMlAudit(payload: AuditRequest, signal?: AbortSignal): Promise<AuditResponse>;
  listIdentifiableMatches(signal?: AbortSignal): Promise<IdentifiableMatchesResponse>;
  identifyMatch(
    params: { match_id: string; k?: number },
    signal?: AbortSignal,
  ): Promise<IdentifyMatchResponse>;
};
