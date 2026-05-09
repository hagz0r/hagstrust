import { GitCompare } from "lucide-react";
import type { Candidate } from "../api/types";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { Panel } from "../components/ui/Panel";
import { Score } from "../components/ui/Score";
import { StatusBadge } from "../components/ui/StatusBadge";

type CandidatesPageProps = {
  candidates: Candidate[];
  isLoading: boolean;
  error: string | null;
};

const columns: DataTableColumn[] = [
  { key: "source", label: "Source" },
  { key: "candidate", label: "Candidate" },
  { key: "game", label: "Game" },
  { key: "scores", label: "Scores" },
  { key: "status", label: "Status" },
  { key: "evidence", label: "Evidence" },
];

export function CandidatesPage({
  candidates,
  isLoading,
  error,
}: CandidatesPageProps) {
  return (
    <Panel
      description="Review-ready similarity results with evidence."
      icon={<GitCompare size={20} />}
      id="candidates"
      title="Linked Account Candidates"
    >
      <DataTable
        columns={columns}
        emptyDetail="Similarity results will populate after feature materialization completes."
        emptyTitle="No candidates found"
        error={error}
        getRowKey={(candidate) => `${candidate.source}-${candidate.candidate}`}
        isLoading={isLoading}
        loadingLabel="Loading candidates"
        renderRow={(candidate) => (
          <tr>
            <td>
              <strong>{candidate.source}</strong>
              <span>{candidate.sourceRank}</span>
            </td>
            <td>
              <strong>{candidate.candidate}</strong>
              <span>{candidate.candidateRank}</span>
            </td>
            <td>{candidate.game}</td>
            <td>
              <div className="score-row score-row-table">
                <Score label="Similarity" value={candidate.similarity} />
                <Score label="Confidence" value={candidate.confidence} />
              </div>
            </td>
            <td>
              <StatusBadge status={candidate.status} />
            </td>
            <td>
              <ul className="evidence table-evidence">
                {candidate.evidence.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </td>
          </tr>
        )}
        rows={candidates}
      />
    </Panel>
  );
}
