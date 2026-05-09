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
          <span className="skeleton-line short" />
          <strong className="skeleton-line metric-value" />
          <div className="bar">
            <span style={{ width: "48%" }} />
          </div>
          <p className="skeleton-line" />
        </div>
      ) : error ? (
        <div className="state-copy state-copy-error">
          <strong>Placement unavailable</strong>
          <span>{error}</span>
        </div>
      ) : placements.length === 0 ? (
        <div className="state-copy">
          <strong>No placement signal</strong>
          <span>Placement summaries will appear after calibrated scoring runs.</span>
        </div>
      ) : (
        <div className="rank-list">
          {placements.map((placement) => (
            <article className="rank-box" key={placement.id}>
              <span>
                {placement.sourceGame} to {placement.targetGame}
              </span>
              <strong>{placement.targetBucket}</strong>
              <div className="bar">
                <span style={{ width: `${Math.round(placement.confidence * 100)}%` }} />
              </div>
              <p>
                Confidence {placement.confidence.toFixed(2)} from universal FPS traits
                and opted-in network data.
              </p>
              <ul className="rank-drivers">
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
