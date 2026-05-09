import { Fragment, type ReactNode } from "react";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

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
    <Table>
        <TableHeader>
          <TableRow>
            {columns.map((column) => (
              <TableHead className={column.className} key={column.key}>
                {column.label}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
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
        </TableBody>
      </Table>
  );
}

function LoadingRows({ colSpan, label }: { colSpan: number; label: string }) {
  return (
    <>
      {Array.from({ length: 3 }, (_, index) => (
        <TableRow key={index}>
          <TableCell colSpan={colSpan}>
            <span className="block h-3 w-full max-w-72 animate-pulse rounded-full bg-muted" />
            {index === 0 ? <span className="sr-only">{label}</span> : null}
          </TableCell>
        </TableRow>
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
    <TableRow>
      <TableCell colSpan={colSpan}>
        <div className="grid gap-1 py-8">
          <strong className={tone === "error" ? "text-destructive" : undefined}>
            {title}
          </strong>
          {detail ? <span className="text-muted-foreground">{detail}</span> : null}
        </div>
      </TableCell>
    </TableRow>
  );
}
