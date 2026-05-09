import { type FormEvent, useState } from "react";
import { PackageSearch, Search } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ErrorState, EmptyState } from "@/components/ui/states";
import { Skeleton } from "@/components/ui/skeleton";
import { apiClient } from "@/api/client";
import type { BatchStatus, BatchStatusResponse } from "@/api/types";
import { useLazyAction } from "@/hooks/useApiResource";

type FormState = {
  tenant_id: string;
  batch_external_id: string;
  game_key: string;
  platform_key: string;
};

const INITIAL_FORM: FormState = {
  tenant_id: "tenant_demo",
  batch_external_id: "week-1",
  game_key: "cs2",
  platform_key: "faceit",
};

export function BatchesPage() {
  const [form, setForm] = useState<FormState>(INITIAL_FORM);
  const { state, run } = useLazyAction(
    (args: FormState, signal) =>
      apiClient.getBatchStatus(
        {
          tenant_id: args.tenant_id.trim(),
          batch_external_id: args.batch_external_id.trim(),
          game_key: args.game_key.trim() || undefined,
          platform_key: args.platform_key.trim() || undefined,
        },
        signal,
      ),
  );

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!form.tenant_id.trim() || !form.batch_external_id.trim()) return;
    void run(form);
  };

  const change =
    (key: keyof FormState) => (event: React.ChangeEvent<HTMLInputElement>) =>
      setForm((prev) => ({ ...prev, [key]: event.target.value }));

  const canSubmit =
    !state.isLoading &&
    form.tenant_id.trim().length > 0 &&
    form.batch_external_id.trim().length > 0;

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
      <Card>
        <CardHeader>
          <CardTitle>Batch lookup</CardTitle>
          <CardDescription>
            Resolve workflow status for a tenant batch.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form className="grid gap-4" onSubmit={submit}>
            <Field
              label="Tenant ID"
              onChange={change("tenant_id")}
              placeholder="tenant_demo"
              required
              value={form.tenant_id}
            />
            <Field
              label="Batch external ID"
              onChange={change("batch_external_id")}
              placeholder="week-1"
              required
              value={form.batch_external_id}
            />
            <Field
              label="Game key"
              onChange={change("game_key")}
              optional
              placeholder="cs2"
              value={form.game_key}
            />
            <Field
              label="Platform key"
              onChange={change("platform_key")}
              optional
              placeholder="faceit"
              value={form.platform_key}
            />
            <Button disabled={!canSubmit} type="submit">
              <Search />
              {state.isLoading ? "Loading…" : "Get status"}
            </Button>
          </form>
        </CardContent>
      </Card>

      <ResultPanel
        data={state.data}
        error={state.error}
        isLoading={state.isLoading}
      />
    </div>
  );
}

function Field({
  label,
  optional = false,
  ...inputProps
}: React.InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  optional?: boolean;
}) {
  return (
    <label className="grid gap-1.5">
      <span className="flex items-baseline justify-between">
        <Label>{label}</Label>
        {optional ? (
          <span className="text-[10px] uppercase text-muted-foreground">
            optional
          </span>
        ) : null}
      </span>
      <Input {...inputProps} />
    </label>
  );
}

function ResultPanel({
  data,
  error,
  isLoading,
}: {
  data: BatchStatusResponse | null;
  error: string | null;
  isLoading: boolean;
}) {
  if (error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Status</CardTitle>
        </CardHeader>
        <CardContent>
          <ErrorState message={error} title="Lookup failed" />
        </CardContent>
      </Card>
    );
  }

  if (isLoading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Status</CardTitle>
          <CardDescription>Resolving workflow state…</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          <Skeleton className="h-8 w-40" />
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-32 w-full" />
        </CardContent>
      </Card>
    );
  }

  if (data === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Status</CardTitle>
          <CardDescription>
            Submit the form to resolve a batch.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <EmptyState
            description="Hagstrust returns workflow status, artifact counts and ingest errors."
            title="No batch selected"
          />
        </CardContent>
      </Card>
    );
  }

  return <BatchStatusCard batch={data} />;
}

function BatchStatusCard({ batch }: { batch: BatchStatusResponse }) {
  const progress =
    batch.artifact_count > 0
      ? Math.round((batch.processed_artifact_count / batch.artifact_count) * 100)
      : 0;

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div>
          <CardTitle className="flex items-center gap-2 text-base">
            <PackageSearch className="size-4 text-muted-foreground" />
            {batch.batch_external_id}
          </CardTitle>
          <CardDescription className="font-mono text-xs">
            {batch.batch_id}
          </CardDescription>
        </div>
        <BatchStatusBadge status={batch.status} />
      </CardHeader>
      <CardContent className="grid gap-6">
        <dl className="grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
          <Field2 label="Tenant" value={batch.tenant_id} />
          <Field2 label="Game" value={batch.game_key || "—"} />
          <Field2 label="Platform" value={batch.platform_key || "—"} />
          <Field2 label="Errors" value={String(batch.error_count)} />
        </dl>

        <div>
          <div className="mb-2 flex items-baseline justify-between text-sm">
            <span className="text-muted-foreground">Artifacts processed</span>
            <span className="tabular-nums">
              {batch.processed_artifact_count.toLocaleString()} /{" "}
              {batch.artifact_count.toLocaleString()}
            </span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full bg-foreground transition-all"
              style={{ width: `${Math.min(100, progress)}%` }}
            />
          </div>
        </div>

        {batch.errors.length > 0 ? (
          <div>
            <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Errors
            </p>
            <ul className="grid gap-1 rounded-md border border-destructive/30 bg-destructive/5 p-3 text-sm">
              {batch.errors.map((message, index) => (
                <li className="text-foreground/90" key={`${index}-${message}`}>
                  {message}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function Field2({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-muted-foreground">
        {label}
      </dt>
      <dd className="mt-1 truncate font-medium text-foreground">{value}</dd>
    </div>
  );
}

function BatchStatusBadge({ status }: { status: BatchStatus }) {
  const variant: React.ComponentProps<typeof Badge>["variant"] =
    status === "completed"
      ? "success"
      : status === "processing" || status === "queued" || status === "uploading"
        ? "warning"
        : status === "failed"
          ? "destructive"
          : "muted";
  return (
    <Badge className="uppercase" variant={variant}>
      {status}
    </Badge>
  );
}
