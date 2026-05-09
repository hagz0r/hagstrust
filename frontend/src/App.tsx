import { ShellLayout } from "./components/layout/ShellLayout";
import { useDashboardData } from "./hooks/useDashboardData";
import { AdaptersPage } from "./pages/AdaptersPage";
import { BatchesPage } from "./pages/BatchesPage";
import { CandidatesPage } from "./pages/CandidatesPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RankPlacementPage } from "./pages/RankPlacementPage";

export function App() {
  const { data, isLoading, error } = useDashboardData();

  return (
    <ShellLayout>
      <OverviewPage
        error={error}
        isLoading={isLoading}
        metrics={data?.metrics ?? []}
      />

      <section className="split">
        <BatchesPage
          batches={data?.batches ?? []}
          error={error}
          isLoading={isLoading}
        />
        <RankPlacementPage
          error={error}
          isLoading={isLoading}
          placements={data?.rankPlacements ?? []}
        />
      </section>

      <CandidatesPage
        candidates={data?.candidates ?? []}
        error={error}
        isLoading={isLoading}
      />
      <AdaptersPage
        adapters={data?.adapters ?? []}
        error={error}
        isLoading={isLoading}
      />
    </ShellLayout>
  );
}
