import { Layers3 } from "lucide-react";
import type { AdapterHealth } from "../api/types";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { Panel } from "../components/ui/Panel";
import { StatusBadge } from "../components/ui/StatusBadge";

type AdaptersPageProps = {
  adapters: AdapterHealth[];
  isLoading: boolean;
  error: string | null;
};

const columns: DataTableColumn[] = [
  { key: "adapter", label: "Adapter" },
  { key: "scope", label: "Scope" },
  { key: "version", label: "Version" },
  { key: "queue", label: "Queue" },
  { key: "latency", label: "Latency" },
  { key: "health", label: "Health" },
  { key: "lastSync", label: "Last Sync" },
];

export function AdaptersPage({ adapters, isLoading, error }: AdaptersPageProps) {
  return (
    <Panel
      description="Adapter readiness for partner ingest and scoring surfaces."
      icon={<Layers3 size={20} />}
      id="adapters"
      title="Adapters"
    >
      <DataTable
        columns={columns}
        emptyDetail="Registered adapter health checks will appear here."
        emptyTitle="No adapters registered"
        error={error}
        getRowKey={(adapter) => adapter.id}
        isLoading={isLoading}
        loadingLabel="Loading adapters"
        renderRow={(adapter) => (
          <tr>
            <td>
              <strong>{adapter.name}</strong>
              <span>{adapter.id}</span>
            </td>
            <td>{adapter.scope}</td>
            <td>{adapter.version}</td>
            <td>{adapter.queueDepth.toLocaleString()}</td>
            <td>{adapter.latencyMs > 0 ? `${adapter.latencyMs} ms` : "n/a"}</td>
            <td>
              <StatusBadge status={adapter.health} />
            </td>
            <td>{adapter.lastSyncAt}</td>
          </tr>
        )}
        rows={adapters}
      />
    </Panel>
  );
}
