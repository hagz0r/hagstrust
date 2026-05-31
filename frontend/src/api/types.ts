export type BatchStatus =
  | "created"
  | "uploading"
  | "queued"
  | "processing"
  | "completed"
  | "failed";

export type FeedbackDecision =
  | "confirmed_link"
  | "false_positive"
  | "ignored"
  | "escalated";

export type FeedbackStatus = "accepted";

export type AccountKeyInput = {
  tenant_id: string;
  game_key: string;
  platform_key: string;
  external_user_id: string;
};

export type ValidationIssue = {
  path: string;
  message: string;
  severity: string;
};

export type WorkflowStep = {
  stage: string;
  state: string;
  reason: string | null;
};

export type BatchPlanResponse = {
  game_key: string;
  platform_key: string;
  batch_external_id: string;
  runnable: boolean;
  artifact_count: number;
  steps: WorkflowStep[];
  validation_errors: ValidationIssue[];
  validation_warnings: ValidationIssue[];
};

export type BatchStatusResponse = {
  batch_id: string;
  tenant_id: string;
  game_key: string;
  platform_key: string;
  batch_external_id: string;
  status: BatchStatus;
  artifact_count: number;
  processed_artifact_count: number;
  error_count: number;
  errors: string[];
};

export type EvidenceItem = {
  kind: string;
  score: number;
  description: string;
  metadata: Record<string, unknown>;
};

export type LinkedCandidate = {
  source_account: string;
  candidate_account: string;
  similarity_score: number;
  link_confidence: number;
  evidence: EvidenceItem[];
  model_version: string;
  metadata: Record<string, unknown>;
};

export type LinkedCandidatesResponse = {
  source_account: string;
  candidates: LinkedCandidate[];
  total_count: number;
  model_version: string;
  metadata: Record<string, unknown>;
};

export type AdapterCapabilities = {
  supports_batch_artifacts: boolean;
  supports_lazy_fetch: boolean;
  supported_artifact_types: string[];
  emits_canonical_events: boolean;
  emits_universal_traits: boolean;
};

export type Adapter = {
  game_key: string;
  adapter_version: string;
  capabilities: AdapterCapabilities;
  metadata: Record<string, unknown>;
};

export type AdapterListingResponse = {
  adapters: Adapter[];
  count: number;
};

export type FeedbackSubmitResponse = {
  feedback_id: string;
  status: FeedbackStatus;
  decision: FeedbackDecision;
  source_account: string;
  candidate_account: string;
  note: string | null;
  metadata: Record<string, unknown>;
};

export type FeedbackSubmitRequest = {
  source_account: AccountKeyInput;
  candidate_account: AccountKeyInput;
  decision: FeedbackDecision;
  note?: string;
  metadata?: Record<string, unknown>;
};

export type HealthResponse = { status: string };

export type Game = {
  game_key: string;
  display_name: string;
  adapter_version: string;
  feature_version: string;
  accepted_extensions: string[];
  supported_artifact_types: string[];
  emits_universal_traits: boolean;
};

export type GamesListResponse = {
  games: Game[];
  count: number;
};

export type AnalyzeJobStatus =
  | "pending"
  | "downloading"
  | "parsing"
  | "persisting"
  | "done"
  | "failed";

export type AnalyzeJobCreatedResponse = {
  job_id: string;
  status: AnalyzeJobStatus;
  demos_uploaded: number;
};

export type JobStatusResponse = {
  job_id: string;
  status: AnalyzeJobStatus;
  current_stage: string | null;
  total_demos: number | null;
  parsed_demos: number | null;
  feature_sets: number | null;
  fingerprints: number | null;
  total_urls: number | null;
  downloaded_urls: number | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  metadata: Record<string, unknown>;
};

export type AnalyzeFromUrlsRequest = {
  urls: string[];
  game_key?: string;
};

export type MatchItem = {
  match_id: string;
  external_match_id: string;
  map_name: string | null;
  started_at: string | null;
  team_name: string | null;
};

export type PlayerItem = {
  account_id: string;
  external_user_id: string;
  canonical_name: string | null;
  matches: MatchItem[];
};

export type JobPlayersResponse = {
  job_id: string;
  players: PlayerItem[];
};

export type SimilarityScope = "per_match" | "aggregated";

export type SimilaritySearchRequest = {
  account_id: string;
  match_id?: string | null;
  feature_version?: string;
  scope: SimilarityScope;
  top_n?: number;
};

export type SimilarityCandidate = {
  account_id: string;
  external_user_id: string;
  canonical_name: string | null;
  match_id: string | null;
  external_match_id: string | null;
  map_name: string | null;
  similarity: number;
  confidence: number;
  sample_count: number | null;
  completeness_score: number | null;
  same_player: boolean;
};

export type SimilaritySearchResponse = {
  source_account_id: string;
  source_external_user_id: string;
  source_match_id: string | null;
  feature_version: string;
  scope: string;
  candidates: SimilarityCandidate[];
};

export type UploadProgress = {
  loaded: number;
  total: number;
};

export type AnalyzeJobUploadOptions = {
  game_key?: string;
  onProgress?: (progress: UploadProgress) => void;
  signal?: AbortSignal;
};

export type JobEventFrame =
  | ({ type: "job.snapshot" | "job.update" } & {
      job_id: string;
      status: AnalyzeJobStatus;
      metadata: Record<string, unknown>;
      error: string | null;
      started_at: string | null;
      finished_at: string | null;
    })
  | { type: "heartbeat" }
  | { type: "error"; message: string };

export type MatchListItem = {
  match_id: string;
  external_match_id: string;
  map_name: string | null;
  total_rounds: number | null;
  started_at: string | null;
  has_source_demo: boolean;
};

export type MatchListResponse = {
  matches: MatchListItem[];
  count: number;
};

export type PositionPoint = {
  tick: number;
  round: number | null;
  side: string;
  x: number;
  y: number;
};

export type PositionPlayer = {
  account_id: string | null;
  canonical_name: string | null;
  external_user_id: string;
  team_name: string | null;
  display_name_from_demo: string | null;
  points: PositionPoint[];
};

export type MatchPositionsResponse = {
  match_id: string;
  external_match_id: string;
  map_name: string | null;
  total_rounds: number | null;
  downsample_every: number;
  tickrate: number;
  round_start_ticks: Record<string, number>;
  round_end_ticks: Record<string, number>;
  players: PositionPlayer[];
};

export type MapData = {
  map_name: string;
  pos_x: number;
  pos_y: number;
  scale: number;
  rotate: number;
  zoom: number;
};

export type AtlasPoint = {
  steamid: string;
  match_id: string;
  x: number;
  y: number;
  n_segments: number;
};

export type AtlasResponse = {
  version: number;
  checkpoint: string;
  embedding_dim: number;
  n_points: number;
  n_players: number;
  n_matches: number;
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
};

export type NeighborsResponse = {
  query: { steamid: string; match_id: string };
  k: number;
  same_player_in_atlas: number;
  neighbors: Neighbor[];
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
  listGames(signal?: AbortSignal): Promise<GamesListResponse>;
  listAdapters(signal?: AbortSignal): Promise<AdapterListingResponse>;
  getBatchStatus(
    params: {
      tenant_id: string;
      batch_external_id: string;
      game_key?: string;
      platform_key?: string;
    },
    signal?: AbortSignal,
  ): Promise<BatchStatusResponse>;
  listLinkedCandidates(
    params: AccountKeyInput & { limit?: number },
    signal?: AbortSignal,
  ): Promise<LinkedCandidatesResponse>;
  submitFeedback(
    payload: FeedbackSubmitRequest,
    signal?: AbortSignal,
  ): Promise<FeedbackSubmitResponse>;
  createAnalyzeJob(
    files: File[],
    options?: AnalyzeJobUploadOptions,
  ): Promise<AnalyzeJobCreatedResponse>;
  createAnalyzeJobFromUrls(
    payload: AnalyzeFromUrlsRequest,
    signal?: AbortSignal,
  ): Promise<AnalyzeJobCreatedResponse>;
  listMatches(signal?: AbortSignal): Promise<MatchListResponse>;
  getMatchPositions(
    matchId: string,
    signal?: AbortSignal,
  ): Promise<MatchPositionsResponse>;
  getMapData(mapName: string, signal?: AbortSignal): Promise<MapData>;
  mapRadarUrl(mapName: string): string;
  getJobStatus(
    jobId: string,
    signal?: AbortSignal,
  ): Promise<JobStatusResponse>;
  getJobPlayers(
    jobId: string,
    signal?: AbortSignal,
  ): Promise<JobPlayersResponse>;
  searchSimilar(
    payload: SimilaritySearchRequest,
    signal?: AbortSignal,
  ): Promise<SimilaritySearchResponse>;
  getMlAtlas(signal?: AbortSignal): Promise<AtlasResponse>;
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
