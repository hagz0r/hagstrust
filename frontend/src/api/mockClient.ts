import { mockDashboardData } from "./mockData";
import type {
  Batch,
  Candidate,
  DashboardData,
  HagstrustApiClient,
  RankPlacement,
  AdapterHealth,
} from "./types";

const MOCK_LATENCY_MS = 180;

function clone<T>(payload: T): T {
  return JSON.parse(JSON.stringify(payload)) as T;
}

function respond<T>(payload: T): Promise<T> {
  return new Promise((resolve) => {
    setTimeout(() => resolve(clone(payload)), MOCK_LATENCY_MS);
  });
}

export const mockApiClient: HagstrustApiClient = {
  getDashboard: (): Promise<DashboardData> => respond(mockDashboardData),
  getBatches: (): Promise<Batch[]> => respond(mockDashboardData.batches),
  getCandidates: (): Promise<Candidate[]> => respond(mockDashboardData.candidates),
  getRankPlacements: (): Promise<RankPlacement[]> =>
    respond(mockDashboardData.rankPlacements),
  getAdapters: (): Promise<AdapterHealth[]> => respond(mockDashboardData.adapters),
};
