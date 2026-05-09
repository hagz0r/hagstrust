import { type FormEvent, useState } from "react";
import { Check, GitCompare, Search, ShieldAlert, ThumbsDown, Undo2 } from "lucide-react";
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
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState, EmptyState } from "@/components/ui/states";
import { apiClient } from "@/api/client";
import type {
  AccountKeyInput,
  EvidenceItem,
  FeedbackDecision,
  LinkedCandidate,
  LinkedCandidatesResponse,
} from "@/api/types";
import { useLazyAction } from "@/hooks/useApiResource";
import { cn } from "@/lib/utils";

type FormState = AccountKeyInput & { limit: string };

const INITIAL_FORM: FormState = {
  tenant_id: "tenant_demo",
  game_key: "cs2",
  platform_key: "faceit",
  external_user_id: "player1",
  limit: "10",
};

export function CandidatesPage() {
  const [form, setForm] = useState<FormState>(INITIAL_FORM);
  const [sourceAccount, setSourceAccount] = useState<AccountKeyInput | null>(null);
  const search = useLazyAction(
    (args: FormState, signal) => {
      const limitValue = Number.parseInt(args.limit, 10);
      return apiClient.listLinkedCandidates(
        {
          tenant_id: args.tenant_id.trim(),
          game_key: args.game_key.trim(),
          platform_key: args.platform_key.trim(),
          external_user_id: args.external_user_id.trim(),
          limit: Number.isFinite(limitValue) && limitValue > 0 ? limitValue : 10,
        },
        signal,
      );
    },
  );

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const required = [
      form.tenant_id,
      form.game_key,
      form.platform_key,
      form.external_user_id,
    ];
    if (required.some((value) => value.trim().length === 0)) return;
    setSourceAccount({
      tenant_id: form.tenant_id.trim(),
      game_key: form.game_key.trim(),
      platform_key: form.platform_key.trim(),
      external_user_id: form.external_user_id.trim(),
    });
    void search.run(form);
  };

  const change =
    (key: keyof FormState) => (event: React.ChangeEvent<HTMLInputElement>) =>
      setForm((prev) => ({ ...prev, [key]: event.target.value }));

  const canSubmit =
    !search.state.isLoading &&
    [
      form.tenant_id,
      form.game_key,
      form.platform_key,
      form.external_user_id,
    ].every((value) => value.trim().length > 0);

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
      <Card className="self-start">
        <CardHeader>
          <CardTitle>Account lookup</CardTitle>
          <CardDescription>
            Source account whose linked candidates should be returned.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form className="grid gap-4" onSubmit={submit}>
            <Field
              label="Tenant ID"
              onChange={change("tenant_id")}
              required
              value={form.tenant_id}
            />
            <Field
              label="Game key"
              onChange={change("game_key")}
              required
              value={form.game_key}
            />
            <Field
              label="Platform key"
              onChange={change("platform_key")}
              required
              value={form.platform_key}
            />
            <Field
              label="External user ID"
              onChange={change("external_user_id")}
              required
              value={form.external_user_id}
            />
            <Field
              inputMode="numeric"
              label="Limit"
              onChange={change("limit")}
              optional
              value={form.limit}
            />
            <Button disabled={!canSubmit} type="submit">
              <Search />
              {search.state.isLoading ? "Loading…" : "Find candidates"}
            </Button>
          </form>
        </CardContent>
      </Card>

      <ResultsPanel
        data={search.state.data}
        error={search.state.error}
        isLoading={search.state.isLoading}
        sourceAccount={sourceAccount}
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

function ResultsPanel({
  data,
  error,
  isLoading,
  sourceAccount,
}: {
  data: LinkedCandidatesResponse | null;
  error: string | null;
  isLoading: boolean;
  sourceAccount: AccountKeyInput | null;
}) {
  if (error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Candidates</CardTitle>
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
          <CardTitle>Candidates</CardTitle>
          <CardDescription>Searching the vector index…</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {Array.from({ length: 2 }, (_, index) => (
            <Skeleton className="h-32 w-full" key={index} />
          ))}
        </CardContent>
      </Card>
    );
  }

  if (data === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Candidates</CardTitle>
          <CardDescription>
            Submit the form to query{" "}
            <code className="text-foreground">
              GET /v1/accounts/&#123;…&#125;/linked-candidates
            </code>
            .
          </CardDescription>
        </CardHeader>
        <CardContent>
          <EmptyState
            description="Results show similarity, confidence and evidence for each candidate."
            title="No source account selected"
          />
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base">Source</CardTitle>
            <CardDescription className="font-mono text-xs">
              {data.source_account}
            </CardDescription>
          </div>
          <div className="flex flex-wrap gap-2">
            <Badge variant="muted">model {data.model_version}</Badge>
            <Badge variant="outline">
              {data.candidates.length} of {data.total_count}
            </Badge>
          </div>
        </CardHeader>
      </Card>

      {data.candidates.length === 0 ? (
        <EmptyState
          description="The vector index returned no matches above the active thresholds."
          title="No candidates returned"
        />
      ) : (
        <div className="grid gap-4">
          {data.candidates.map((candidate) => (
            <CandidateCard
              candidate={candidate}
              key={`${candidate.source_account}:${candidate.candidate_account}`}
              sourceAccount={sourceAccount}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function CandidateCard({
  candidate,
  sourceAccount,
}: {
  candidate: LinkedCandidate;
  sourceAccount: AccountKeyInput | null;
}) {
  const candidateAccount = parseStableKey(candidate.candidate_account);
  const sourceFromKey = parseStableKey(candidate.source_account);
  const resolvedSource = sourceAccount ?? sourceFromKey;
  const crossTenant =
    candidateAccount &&
    resolvedSource &&
    candidateAccount.tenant_id !== resolvedSource.tenant_id;
  const crossGame =
    candidateAccount &&
    resolvedSource &&
    candidateAccount.game_key !== resolvedSource.game_key;

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div className="min-w-0">
          <CardTitle className="flex items-center gap-2 text-base">
            <GitCompare className="size-4 text-muted-foreground" />
            <span className="truncate font-mono text-sm font-medium text-foreground">
              {candidate.candidate_account}
            </span>
          </CardTitle>
          <CardDescription className="mt-1 flex flex-wrap gap-1.5">
            {crossTenant ? (
              <Badge variant="warning">cross-tenant</Badge>
            ) : null}
            {crossGame ? <Badge variant="warning">cross-game</Badge> : null}
            <Badge variant="muted">model {candidate.model_version}</Badge>
          </CardDescription>
        </div>
        <ScoreColumn
          confidence={candidate.link_confidence}
          similarity={candidate.similarity_score}
        />
      </CardHeader>
      <CardContent className="grid gap-5">
        <EvidenceList evidence={candidate.evidence} />
        <Separator />
        <FeedbackForm candidate={candidate} sourceAccount={resolvedSource} />
      </CardContent>
    </Card>
  );
}

function ScoreColumn({
  similarity,
  confidence,
}: {
  similarity: number;
  confidence: number;
}) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:flex sm:gap-3">
      <ScoreBlock label="Similarity" tone="primary" value={similarity} />
      <ScoreBlock label="Confidence" tone="accent" value={confidence} />
    </div>
  );
}

function ScoreBlock({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone: "primary" | "accent";
}) {
  const pct = Math.round(value * 100);
  return (
    <div className="min-w-24 rounded-md border border-border bg-muted/40 px-3 py-2">
      <p className="text-[10px] uppercase tracking-wide text-muted-foreground">
        {label}
      </p>
      <p
        className={cn(
          "mt-0.5 text-xl font-semibold tabular-nums",
          tone === "primary" ? "text-foreground" : "text-emerald-300",
        )}
      >
        {pct}%
      </p>
      <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-muted">
        <div
          className={cn(
            "h-full",
            tone === "primary" ? "bg-foreground" : "bg-emerald-400",
          )}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function EvidenceList({ evidence }: { evidence: EvidenceItem[] }) {
  if (evidence.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">No evidence reported.</p>
    );
  }
  return (
    <div>
      <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
        Evidence
      </p>
      <ul className="grid gap-2">
        {evidence.map((item, index) => (
          <li
            className="rounded-md border border-border bg-card/40 p-3"
            key={`${index}-${item.kind}`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-xs text-muted-foreground">
                {item.kind}
              </span>
              <Badge variant="outline">{Math.round(item.score * 100)}%</Badge>
            </div>
            <p className="mt-1.5 text-sm text-foreground/90">
              {item.description}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

const DECISIONS: { id: FeedbackDecision; label: string; icon: typeof Check }[] = [
  { id: "confirmed_link", label: "Confirm", icon: Check },
  { id: "false_positive", label: "False positive", icon: ThumbsDown },
  { id: "ignored", label: "Ignore", icon: Undo2 },
  { id: "escalated", label: "Escalate", icon: ShieldAlert },
];

function FeedbackForm({
  candidate,
  sourceAccount,
}: {
  candidate: LinkedCandidate;
  sourceAccount: AccountKeyInput | null;
}) {
  const candidateAccount = parseStableKey(candidate.candidate_account);
  const [note, setNote] = useState("");
  const [decision, setDecision] = useState<FeedbackDecision>("confirmed_link");
  const submission = useLazyAction(
    (
      args: { decision: FeedbackDecision; note: string },
      signal,
    ) => {
      if (!sourceAccount || !candidateAccount) {
        throw new Error(
          "Cannot determine account keys. Re-run the lookup to populate them.",
        );
      }
      return apiClient.submitFeedback(
        {
          source_account: sourceAccount,
          candidate_account: candidateAccount,
          decision: args.decision,
          note: args.note.trim() || undefined,
        },
        signal,
      );
    },
  );

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submission.run({ decision, note });
  };

  const disabled =
    submission.state.isLoading || sourceAccount === null || candidateAccount === null;

  return (
    <form className="grid gap-3" onSubmit={submit}>
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        Submit feedback
      </p>
      <div className="flex flex-wrap gap-1.5">
        {DECISIONS.map((option) => {
          const Icon = option.icon;
          const isActive = decision === option.id;
          return (
            <button
              className={cn(
                "inline-flex items-center gap-1.5 rounded-md border border-border px-3 py-1.5 text-xs font-medium transition-colors",
                isActive
                  ? "border-transparent bg-foreground text-background"
                  : "bg-card text-muted-foreground hover:text-foreground",
              )}
              key={option.id}
              onClick={() => setDecision(option.id)}
              type="button"
            >
              <Icon className="size-3.5" />
              {option.label}
            </button>
          );
        })}
      </div>
      <Input
        onChange={(event) => setNote(event.target.value)}
        placeholder="Optional note for the reviewer"
        value={note}
      />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button disabled={disabled} size="sm" type="submit">
          {submission.state.isLoading ? "Submitting…" : "Send feedback"}
        </Button>
        {submission.state.error ? (
          <span className="text-xs text-destructive">
            {submission.state.error}
          </span>
        ) : submission.state.data ? (
          <span className="text-xs text-emerald-300">
            Saved as {submission.state.data.feedback_id}
          </span>
        ) : null}
      </div>
    </form>
  );
}

function parseStableKey(value: string): AccountKeyInput | null {
  const parts = value.split(":");
  if (parts.length !== 4 || parts.some((part) => part.length === 0)) return null;
  const [tenant_id, game_key, platform_key, external_user_id] = parts;
  return { tenant_id, game_key, platform_key, external_user_id };
}
