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

export type ApiClient = {
  health(signal?: AbortSignal): Promise<HealthResponse>;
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
};
