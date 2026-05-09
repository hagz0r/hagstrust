import { ShellLayout } from "./components/layout/ShellLayout";
import { ActivityCharts } from "./components/dashboard/ActivityCharts";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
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
      <section className="flex flex-col gap-4 xl:flex-row xl:items-end xl:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-normal">Statistics</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            Global ingest, behavioral fingerprints, linked accounts, and review flow.
          </p>
        </div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <Tabs defaultValue="30d">
            <TabsList>
              <TabsTrigger value="7d">7D</TabsTrigger>
              <TabsTrigger value="30d">30D</TabsTrigger>
              <TabsTrigger value="3m">3 mo</TabsTrigger>
              <TabsTrigger value="1y">1 yr</TabsTrigger>
              <TabsTrigger value="all">All</TabsTrigger>
            </TabsList>
          </Tabs>
          <Tabs defaultValue="day">
            <TabsList>
              <TabsTrigger value="day">Day</TabsTrigger>
              <TabsTrigger value="month">Month</TabsTrigger>
              <TabsTrigger value="quarter">Quarter</TabsTrigger>
              <TabsTrigger value="year">Year</TabsTrigger>
            </TabsList>
          </Tabs>
        </div>
      </section>

      <OverviewPage
        error={error}
        isLoading={isLoading}
        metrics={data?.metrics ?? []}
      />

      <ActivityCharts activity={data?.activity ?? []} />

      <section className="grid gap-6 xl:grid-cols-[minmax(0,1.55fr)_minmax(340px,0.75fr)]">
        <BatchesPage batches={data?.batches ?? []} error={error} isLoading={isLoading} />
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
