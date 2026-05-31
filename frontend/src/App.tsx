import { useEffect } from "react";
import { ShellLayout, type ConnectionStatus } from "@/components/layout/ShellLayout";
import { AdaptersPage } from "@/pages/AdaptersPage";
import { AnalyzePage } from "@/pages/AnalyzePage";
import { AuditPlaygroundPage } from "@/pages/AuditPlaygroundPage";
import { BatchesPage } from "@/pages/BatchesPage";
import { CandidatesPage } from "@/pages/CandidatesPage";
import { EmbeddingAtlasPage } from "@/pages/EmbeddingAtlasPage";
import { HeatmapPage } from "@/pages/HeatmapPage";
import { NeighborExplorerPage } from "@/pages/NeighborExplorerPage";
import { RoundIdentifierPage } from "@/pages/RoundIdentifierPage";
import { apiClient } from "@/api/client";
import { useApiResource } from "@/hooks/useApiResource";
import { useHashRoute } from "@/lib/hashRoute";

const HEALTH_POLL_MS = 30_000;

export function App() {
  const [view, setView] = useHashRoute();
  const health = useApiResource(
    (signal) => apiClient.health(signal),
    [],
  );

  useEffect(() => {
    const id = window.setInterval(health.refetch, HEALTH_POLL_MS);
    return () => window.clearInterval(id);
  }, [health.refetch]);

  const connection = resolveConnection(health);

  return (
    <ShellLayout
      connection={connection}
      onSelectView={setView}
      view={view}
    >
      {view === "analyze" ? <AnalyzePage /> : null}
      {view === "heatmap" ? <HeatmapPage /> : null}
      {view === "adapters" ? <AdaptersPage /> : null}
      {view === "batches" ? <BatchesPage /> : null}
      {view === "candidates" ? <CandidatesPage /> : null}
      {view === "embeddings" ? <EmbeddingAtlasPage /> : null}
      {view === "neighbors" ? <NeighborExplorerPage /> : null}
      {view === "audit" ? <AuditPlaygroundPage /> : null}
      {view === "identify" ? <RoundIdentifierPage /> : null}
    </ShellLayout>
  );
}

function resolveConnection(health: {
  data: { status: string } | null;
  isLoading: boolean;
  error: string | null;
}): ConnectionStatus {
  if (health.isLoading && health.data === null && !health.error) return "checking";
  if (health.error) return health.error.startsWith("Network") ? "offline" : "degraded";
  if (health.data?.status === "ok") return "healthy";
  return health.data ? "degraded" : "offline";
}
