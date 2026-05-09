import type { MetricSummary } from "../api/types";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Activity, BadgeCheck, Database, GitCompare, ShieldCheck } from "lucide-react";

type OverviewPageProps = {
  metrics: MetricSummary[];
  isLoading: boolean;
  error: string | null;
};

const metricIcons = [Database, Activity, GitCompare, BadgeCheck];

export function OverviewPage({ metrics, isLoading, error }: OverviewPageProps) {
  if (isLoading) {
    return (
      <section className="grid gap-5 md:grid-cols-2 xl:grid-cols-4" id="overview">
        {Array.from({ length: 4 }, (_, index) => (
          <Card key={index}>
            <CardContent className="grid gap-3 p-7">
              <span className="h-3 w-28 animate-pulse rounded-full bg-muted" />
              <span className="h-8 w-24 animate-pulse rounded-full bg-muted" />
            </CardContent>
          </Card>
        ))}
      </section>
    );
  }

  if (error) {
    return (
      <section className="grid gap-5 md:grid-cols-2 xl:grid-cols-4" id="overview">
        <Card>
          <CardContent className="grid gap-2 p-7">
            <span className="text-sm text-muted-foreground">Dashboard unavailable</span>
            <strong className="text-3xl">--</strong>
          </CardContent>
        </Card>
      </section>
    );
  }

  if (metrics.length === 0) {
    return (
      <section className="grid gap-5 md:grid-cols-2 xl:grid-cols-4" id="overview">
        <Card>
          <CardContent className="grid gap-2 p-7">
            <span className="text-sm text-muted-foreground">No metrics received</span>
            <strong className="text-3xl">0</strong>
          </CardContent>
        </Card>
      </section>
    );
  }

  return (
    <section className="grid gap-5 md:grid-cols-2 xl:grid-cols-4" id="overview">
      {metrics.map((metric, index) => {
        const Icon = metricIcons[index] ?? ShieldCheck;
        return (
          <Card className="bg-card/95" key={metric.label}>
            <CardHeader className="flex flex-row items-start justify-between space-y-0 pb-2">
              <span className="text-sm font-semibold">{metric.label}</span>
              <Icon className="size-5 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <strong className="block text-3xl font-bold tracking-normal">{metric.value}</strong>
              <span className="mt-1 block text-sm text-muted-foreground">{metric.detail}</span>
            </CardContent>
          </Card>
        );
      })}
    </section>
  );
}
