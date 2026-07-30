import { useEffect } from "react";
import { ShellLayout, type ConnectionStatus } from "@/components/layout/ShellLayout";
import { AuditPlaygroundPage } from "@/pages/AuditPlaygroundPage";
import { EmbeddingAtlasPage } from "@/pages/EmbeddingAtlasPage";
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
