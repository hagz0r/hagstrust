import { BarChart3 } from "lucide-react";
import type { RankPlacement } from "../api/types";
import { Panel } from "../components/ui/Panel";

type RankPlacementPageProps = {
  placements: RankPlacement[];
  isLoading: boolean;
  error: string | null;
};

export function RankPlacementPage({
  placements,
  isLoading,
  error,
}: RankPlacementPageProps) {
  return (
    <Panel
      compact
      description="Cross-game placement signal."
      icon={<BarChart3 size={20} />}
      id="rank-placement"
      title="Rank Placement"
    >
      {isLoading ? (
        <div className="rank-box">
          <span className="h-3 w-24 animate-pulse rounded-full bg-muted" />
          <strong className="h-8 w-44 animate-pulse rounded-full bg-muted" />
          <div className="h-2 overflow-hidden rounded-full bg-muted">
            <span className="block h-full bg-primary" style={{ width: "48%" }} />
          </div>
          <p className="h-3 w-full animate-pulse rounded-full bg-muted" />
        </div>
      ) : error ? (
        <div className="grid gap-1 text-sm text-muted-foreground">
          <strong>Placement unavailable</strong>
          <span>{error}</span>
        </div>
      ) : placements.length === 0 ? (
        <div className="grid gap-1 text-sm text-muted-foreground">
          <strong>No placement signal</strong>
          <span>Placement summaries will appear after calibrated scoring runs.</span>
        </div>
      ) : (
        <div className="grid gap-5">
          {placements.map((placement) => (
            <article className="grid gap-3" key={placement.id}>
              <span className="text-xs font-semibold uppercase text-muted-foreground">
                {placement.sourceGame} to {placement.targetGame}
              </span>
              <strong className="text-2xl">{placement.targetBucket}</strong>
              <div className="h-2 overflow-hidden rounded-full bg-muted">
                <span
                  className="block h-full bg-emerald-500"
                  style={{ width: `${Math.round(placement.confidence * 100)}%` }}
                />
              </div>
              <p className="text-sm text-muted-foreground">
                Confidence {placement.confidence.toFixed(2)} from universal FPS traits
                and opted-in network data.
              </p>
              <ul className="list-disc pl-4 text-xs leading-5 text-muted-foreground">
                {placement.drivers.map((driver) => (
                  <li key={driver}>{driver}</li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      )}
    </Panel>
  );
}
