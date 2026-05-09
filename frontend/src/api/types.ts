export type MetricTone = "blue" | "green" | "amber" | "violet";

export type BatchStatus = "processing" | "completed" | "failed";

export type CandidateStatus = "review" | "high" | "low";

export type AdapterHealthStatus = "healthy" | "degraded" | "offline";

export type MetricSummary = {
  label: string;
  value: string;
  tone: MetricTone;
};

export type Batch = {
  id: string;
  partner: string;
  game: string;
  artifacts: number;
  players: number;
  status: BatchStatus;
  receivedAt: string;
};

export type Candidate = {
  source: string;
  candidate: string;
  sourceRank: string;
  candidateRank: string;
  game: string;
  similarity: number;
  confidence: number;
  status: CandidateStatus;
  evidence: string[];
};

export type RankPlacement = {
  id: string;
  sourceAccount: string;
  sourceGame: string;
  targetGame: string;
  targetBucket: string;
  confidence: number;
  drivers: string[];
};

export type AdapterHealth = {
  id: string;
  name: string;
  scope: string;
  version: string;
  queueDepth: number;
  latencyMs: number;
  health: AdapterHealthStatus;
  lastSyncAt: string;
};

export type DashboardData = {
  metrics: MetricSummary[];
  batches: Batch[];
  candidates: Candidate[];
  rankPlacements: RankPlacement[];
  adapters: AdapterHealth[];
};

export type HagstrustApiClient = {
  getDashboard: () => Promise<DashboardData>;
  getBatches: () => Promise<Batch[]>;
  getCandidates: () => Promise<Candidate[]>;
  getRankPlacements: () => Promise<RankPlacement[]>;
  getAdapters: () => Promise<AdapterHealth[]>;
};
