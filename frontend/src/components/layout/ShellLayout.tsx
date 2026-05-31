import type { ReactNode } from "react";
import {
  Fingerprint,
  FlaskConical,
  LogIn,
  LogOut,
  ScatterChart,
  Search,
  ShieldCheck,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import type { ViewId } from "@/lib/hashRoute";
import { apiBaseUrl, apiClient } from "@/api/client";
import { useCurrentUser } from "@/hooks/useCurrentUser";

type NavItem = {
  id: ViewId;
  label: string;
  description: string;
  icon: typeof ScatterChart;
};

const NAV_ITEMS: NavItem[] = [
  {
    id: "embeddings",
    label: "Embedding Atlas",
    description: "UMAP map of motor-encoder embeddings, click a point to inspect a player",
    icon: ScatterChart,
  },
  {
    id: "neighbors",
    label: "Neighbor Explorer",
    description: "Pick a (player, match) and inspect the top-K nearest by cosine",
    icon: Search,
  },
  {
    id: "audit",
    label: "Audit Playground",
    description: "Toggle channels / magnitude removal and watch recall@K change",
    icon: FlaskConical,
  },
  {
    id: "identify",
    label: "Round Identifier",
    description: "Pick a match — predict every (player, round) from a single 64-second tensor",
    icon: Fingerprint,
  },
];

export type ConnectionStatus = "healthy" | "degraded" | "offline" | "checking";

type ShellLayoutProps = {
  children: ReactNode;
  view: ViewId;
  onSelectView: (view: ViewId) => void;
  connection: ConnectionStatus;
};

export function ShellLayout({
  children,
  view,
  onSelectView,
  connection,
}: ShellLayoutProps) {
  const active = NAV_ITEMS.find((item) => item.id === view) ?? NAV_ITEMS[0];
  const auth = useCurrentUser();

  return (
    <div className="min-h-screen bg-background text-foreground">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-[260px] border-r border-border bg-card/40 lg:flex lg:flex-col">
        <div className="flex h-16 items-center gap-3 border-b border-border px-5">
          <div className="grid size-9 place-items-center rounded-md bg-foreground text-background">
            <ShieldCheck size={18} />
          </div>
          <div className="min-w-0">
            <strong className="block truncate text-sm font-semibold">
              Hagstrust
            </strong>
            <span className="text-xs text-muted-foreground">Operator Console</span>
          </div>
        </div>

        <nav aria-label="Primary" className="flex-1 px-3 py-4">
          <p className="px-3 pb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Workspace
          </p>
          <ul className="grid gap-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive = item.id === view;
              return (
                <li key={item.id}>
                  <button
                    aria-current={isActive ? "page" : undefined}
                    className={cn(
                      "flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted-foreground transition-colors",
                      "hover:bg-accent hover:text-accent-foreground",
                      isActive && "bg-accent text-accent-foreground",
                    )}
                    onClick={() => onSelectView(item.id)}
                    type="button"
                  >
                    <Icon size={16} />
                    {item.label}
                  </button>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="border-t border-border p-4">
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            API endpoint
          </p>
          <code className="mt-2 block break-all rounded-md bg-muted px-2 py-1.5 text-[11px] text-foreground">
            {apiBaseUrl}
          </code>
          <ConnectionBadge status={connection} className="mt-3" />
        </div>
      </aside>

      <div className="min-h-screen lg:pl-[260px]">
        <header className="sticky top-0 z-10 border-b border-border bg-background/85 backdrop-blur">
          <div className="flex flex-col gap-3 px-6 py-5 xl:flex-row xl:items-end xl:justify-between">
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                {active.label}
              </p>
              <h1 className="mt-1 text-xl font-semibold tracking-tight">
                {active.description}
              </h1>
            </div>
            <div className="flex items-center gap-3">
              <MobileNav onSelect={onSelectView} view={view} />
              <AuthWidget auth={auth} />
            </div>
          </div>
          <Separator />
        </header>

        <main className="grid gap-6 p-6">{children}</main>
      </div>
    </div>
  );
}

function AuthWidget({
  auth,
}: {
  auth: ReturnType<typeof useCurrentUser>;
}) {
  if (auth.status === "loading") {
    return <Skeleton className="h-8 w-32" />;
  }

  if (auth.status === "anonymous") {
    return (
      <a
        className={cn(
          "flex items-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium",
          "text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground",
        )}
        href={apiClient.loginUrl()}
      >
        <LogIn size={16} />
        Sign in with Google
      </a>
    );
  }

  return (
    <div className="flex items-center gap-2">
      {auth.user.picture ? (
        <img
          alt={auth.user.name}
          className="size-8 rounded-full object-cover"
          src={auth.user.picture}
        />
      ) : (
        <div className="grid size-8 place-items-center rounded-full bg-muted text-xs font-medium">
          {auth.user.name.slice(0, 1).toUpperCase()}
        </div>
      )}
      <span className="max-w-[120px] truncate text-sm font-medium">
        {auth.user.name || auth.user.email}
      </span>
      <button
        aria-label="Sign out"
        className={cn(
          "rounded-md p-1.5 text-muted-foreground transition-colors",
          "hover:bg-accent hover:text-accent-foreground",
        )}
        onClick={() => apiClient.logout().then(() => auth.refetch())}
        type="button"
      >
        <LogOut size={16} />
      </button>
    </div>
  );
}

function ConnectionBadge({
  status,
  className,
}: {
  status: ConnectionStatus;
  className?: string;
}) {
  const variant =
    status === "healthy"
      ? "success"
      : status === "degraded"
        ? "warning"
        : status === "offline"
          ? "destructive"
          : "muted";
  const label =
    status === "healthy"
      ? "Connected"
      : status === "degraded"
        ? "Degraded"
        : status === "offline"
          ? "Offline"
          : "Checking";
  return (
    <Badge className={cn("gap-1.5", className)} variant={variant}>
      <span
        className={cn(
          "size-1.5 rounded-full",
          status === "healthy" && "bg-emerald-400",
          status === "degraded" && "bg-amber-400",
          status === "offline" && "bg-red-400",
          status === "checking" && "bg-muted-foreground",
        )}
      />
      {label}
    </Badge>
  );
}

function MobileNav({
  view,
  onSelect,
}: {
  view: ViewId;
  onSelect: (view: ViewId) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1 rounded-md border border-border bg-card p-1 lg:hidden">
      {NAV_ITEMS.map((item) => {
        const isActive = item.id === view;
        return (
          <button
            aria-current={isActive ? "page" : undefined}
            className={cn(
              "rounded-sm px-3 py-1.5 text-xs font-medium",
              isActive
                ? "bg-accent text-accent-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
            key={item.id}
            onClick={() => onSelect(item.id)}
            type="button"
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}
