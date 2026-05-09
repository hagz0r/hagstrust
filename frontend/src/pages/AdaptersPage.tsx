import { Check, Layers3, RefreshCw, Tag, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ErrorState, EmptyState, LoadingCards } from "@/components/ui/states";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { apiClient } from "@/api/client";
import type { Adapter } from "@/api/types";
import { useApiResource } from "@/hooks/useApiResource";

export function AdaptersPage() {
  const { data, isLoading, error, refetch } = useApiResource(
    (signal) => apiClient.listAdapters(signal),
    [],
  );

  const adapters = data?.adapters ?? [];

  return (
    <div className="grid gap-6">
      <SummaryRow
        adapters={adapters}
        isLoading={isLoading && data === null}
      />

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4">
          <div>
            <CardTitle>Registered adapters</CardTitle>
            <CardDescription>
              Adapters returned by <code className="text-foreground">GET /v1/adapters</code>.
            </CardDescription>
          </div>
          <Button
            disabled={isLoading}
            onClick={refetch}
            size="sm"
            type="button"
            variant="outline"
          >
            <RefreshCw className={isLoading ? "animate-spin" : undefined} />
            Refresh
          </Button>
        </CardHeader>
        <CardContent>
          {isLoading && data === null ? (
            <LoadingCards />
          ) : error ? (
            <ErrorState
              message={error}
              onRetry={refetch}
              title="Could not load adapters"
            />
          ) : adapters.length === 0 ? (
            <EmptyState
              description="Register an adapter on the backend to populate this view."
              title="No adapters registered"
            />
          ) : (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {adapters.map((adapter) => (
                <AdapterCard adapter={adapter} key={adapter.game_key} />
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function SummaryRow({
  adapters,
  isLoading,
}: {
  adapters: Adapter[];
  isLoading: boolean;
}) {
  const totalArtifactTypes = adapters.reduce(
    (sum, adapter) => sum + adapter.capabilities.supported_artifact_types.length,
    0,
  );
  const canonicalEmitters = adapters.filter(
    (adapter) => adapter.capabilities.emits_canonical_events,
  ).length;
  const universalEmitters = adapters.filter(
    (adapter) => adapter.capabilities.emits_universal_traits,
  ).length;

  const stats = [
    { label: "Adapters registered", value: adapters.length },
    { label: "Supported artifact types", value: totalArtifactTypes },
    { label: "Emit canonical events", value: canonicalEmitters },
    { label: "Emit universal traits", value: universalEmitters },
  ];

  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {stats.map((stat) => (
        <Card key={stat.label}>
          <CardContent className="grid gap-2 p-6">
            <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {stat.label}
            </span>
            {isLoading ? (
              <Skeleton className="h-8 w-16" />
            ) : (
              <strong className="text-3xl font-semibold tabular-nums">{stat.value}</strong>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

function AdapterCard({ adapter }: { adapter: Adapter }) {
  const { capabilities } = adapter;
  const flags: { label: string; on: boolean }[] = [
    { label: "Batch artifacts", on: capabilities.supports_batch_artifacts },
    { label: "Lazy fetch", on: capabilities.supports_lazy_fetch },
    { label: "Canonical events", on: capabilities.emits_canonical_events },
    { label: "Universal traits", on: capabilities.emits_universal_traits },
  ];

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-3 pb-3">
        <div className="flex items-start gap-3">
          <div className="grid size-9 place-items-center rounded-md border border-border bg-muted text-muted-foreground">
            <Layers3 size={16} />
          </div>
          <div>
            <CardTitle className="text-base uppercase">{adapter.game_key}</CardTitle>
            <CardDescription>
              v{adapter.adapter_version}
            </CardDescription>
          </div>
        </div>
        <Badge variant="muted">
          {String(adapter.metadata.source ?? "registry")}
        </Badge>
      </CardHeader>
      <CardContent className="grid gap-4">
        <div>
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Capabilities
          </p>
          <ul className="grid gap-1.5">
            {flags.map((flag) => (
              <li
                className="flex items-center gap-2 text-sm"
                key={flag.label}
              >
                {flag.on ? (
                  <Check className="size-4 text-emerald-400" />
                ) : (
                  <X className="size-4 text-muted-foreground" />
                )}
                <span
                  className={
                    flag.on ? "text-foreground" : "text-muted-foreground"
                  }
                >
                  {flag.label}
                </span>
              </li>
            ))}
          </ul>
        </div>

        <Separator />

        <div>
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Artifact types
          </p>
          {capabilities.supported_artifact_types.length === 0 ? (
            <span className="text-sm text-muted-foreground">None declared.</span>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {capabilities.supported_artifact_types.map((type) => (
                <Badge className="gap-1" key={type} variant="outline">
                  <Tag className="size-3" />
                  {type}
                </Badge>
              ))}
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
