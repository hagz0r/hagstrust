import { Database } from "lucide-react";
import type { Batch } from "../api/types";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { Panel } from "../components/ui/Panel";
import { StatusBadge } from "../components/ui/StatusBadge";
import { TableCell, TableRow } from "@/components/ui/table";

type BatchesPageProps = {
  batches: Batch[];
  isLoading: boolean;
  error: string | null;
};

const columns: DataTableColumn[] = [
  { key: "batch", label: "Batch" },
  { key: "partner", label: "Partner" },
  { key: "game", label: "Game" },
  { key: "artifacts", label: "Artifacts" },
  { key: "players", label: "Players" },
  { key: "status", label: "Status" },
];

export function BatchesPage({ batches, isLoading, error }: BatchesPageProps) {
  return (
    <Panel
      description="Partner uploads and workflow state."
      icon={<Database size={20} />}
      id="batches"
      title="Batch Processing"
    >
      <DataTable
        columns={columns}
        emptyDetail="Partner uploads will appear here after ingest starts."
        emptyTitle="No batches queued"
        error={error}
        getRowKey={(batch) => batch.id}
        isLoading={isLoading}
        loadingLabel="Loading batches"
        renderRow={(batch) => (
          <TableRow>
            <TableCell>
              <strong className="block font-medium">{batch.id}</strong>
              <span className="text-xs text-muted-foreground">{batch.receivedAt}</span>
            </TableCell>
            <TableCell>{batch.partner}</TableCell>
            <TableCell>{batch.game}</TableCell>
            <TableCell>{batch.artifacts.toLocaleString()}</TableCell>
            <TableCell>{batch.players.toLocaleString()}</TableCell>
            <TableCell>
              <StatusBadge status={batch.status} />
            </TableCell>
          </TableRow>
        )}
        rows={batches}
      />
    </Panel>
  );
}
