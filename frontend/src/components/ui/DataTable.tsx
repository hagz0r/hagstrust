import { Fragment, type ReactNode } from "react";

export type DataTableColumn = {
  key: string;
  label: string;
  className?: string;
};

type DataTableProps<T> = {
  columns: DataTableColumn[];
  rows: T[];
  getRowKey: (row: T) => string;
  renderRow: (row: T) => ReactNode;
  isLoading?: boolean;
  error?: string | null;
  emptyTitle: string;
  emptyDetail?: string;
  loadingLabel?: string;
};

export function DataTable<T>({
  columns,
  rows,
  getRowKey,
  renderRow,
  isLoading = false,
  error = null,
  emptyTitle,
  emptyDetail,
  loadingLabel = "Loading records",
}: DataTableProps<T>) {
  const colSpan = columns.length;

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {columns.map((column) => (
              <th className={column.className} key={column.key}>
                {column.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {isLoading ? (
            <LoadingRows colSpan={colSpan} label={loadingLabel} />
          ) : error ? (
            <TableStateRow
              colSpan={colSpan}
              detail={error}
              title="Could not load records"
              tone="error"
            />
          ) : rows.length === 0 ? (
            <TableStateRow
              colSpan={colSpan}
              detail={emptyDetail}
              title={emptyTitle}
              tone="empty"
            />
          ) : (
            rows.map((row) => (
              <Fragment key={getRowKey(row)}>{renderRow(row)}</Fragment>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}

function LoadingRows({ colSpan, label }: { colSpan: number; label: string }) {
  return (
    <>
      {Array.from({ length: 3 }, (_, index) => (
        <tr className="table-placeholder" key={index}>
          <td colSpan={colSpan}>
            <span className="skeleton-line" />
            {index === 0 ? <span className="sr-only">{label}</span> : null}
          </td>
        </tr>
      ))}
    </>
  );
}

function TableStateRow({
  colSpan,
  title,
  detail,
  tone,
}: {
  colSpan: number;
  title: string;
  detail?: string;
  tone: "empty" | "error";
}) {
  return (
    <tr className={`table-state table-state-${tone}`}>
      <td colSpan={colSpan}>
        <div>
          <strong>{title}</strong>
          {detail ? <span>{detail}</span> : null}
        </div>
      </td>
    </tr>
  );
}
