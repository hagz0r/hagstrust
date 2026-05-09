import type { MetricSummary } from "../api/types";

type OverviewPageProps = {
  metrics: MetricSummary[];
  isLoading: boolean;
  error: string | null;
};

export function OverviewPage({ metrics, isLoading, error }: OverviewPageProps) {
  if (isLoading) {
    return (
      <section className="metric-grid" id="overview">
        {Array.from({ length: 4 }, (_, index) => (
          <article className="metric metric-skeleton" key={index}>
            <span className="skeleton-line short" />
            <strong className="skeleton-line metric-value" />
          </article>
        ))}
      </section>
    );
  }

  if (error) {
    return (
      <section className="metric-grid" id="overview">
        <article className="metric metric-state">
          <span>Dashboard unavailable</span>
          <strong>--</strong>
        </article>
      </section>
    );
  }

  if (metrics.length === 0) {
    return (
      <section className="metric-grid" id="overview">
        <article className="metric metric-state">
          <span>No metrics received</span>
          <strong>0</strong>
        </article>
      </section>
    );
  }

  return (
    <section className="metric-grid" id="overview">
      {metrics.map((metric) => (
        <article className={`metric metric-${metric.tone}`} key={metric.label}>
          <span>{metric.label}</span>
          <strong>{metric.value}</strong>
        </article>
      ))}
    </section>
  );
}
