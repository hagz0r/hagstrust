import { GitCompare } from "lucide-react";
import type { Candidate } from "../api/types";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { Panel } from "../components/ui/Panel";
import { Score } from "../components/ui/Score";
import { StatusBadge } from "../components/ui/StatusBadge";
import { TableCell, TableRow } from "@/components/ui/table";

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
          <TableRow>
            <TableCell>
              <strong className="block font-medium">{candidate.source}</strong>
              <span className="text-xs text-muted-foreground">{candidate.sourceRank}</span>
            </TableCell>
            <TableCell>
              <strong className="block font-medium">{candidate.candidate}</strong>
              <span className="text-xs text-muted-foreground">{candidate.candidateRank}</span>
            </TableCell>
            <TableCell>{candidate.game}</TableCell>
            <TableCell>
              <div className="flex min-w-52 flex-wrap gap-2">
                <Score label="Similarity" value={candidate.similarity} />
                <Score label="Confidence" value={candidate.confidence} />
              </div>
            </TableCell>
            <TableCell>
              <StatusBadge status={candidate.status} />
            </TableCell>
            <TableCell>
              <ul className="max-w-96 list-disc pl-4 text-xs leading-5 text-muted-foreground">
                {candidate.evidence.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </TableCell>
          </TableRow>
        )}
        rows={candidates}
      />
    </Panel>
  );
}
