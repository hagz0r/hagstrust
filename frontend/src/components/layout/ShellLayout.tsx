import type { ReactNode } from "react";
import {
  Activity,
  BarChart3,
  ChevronDown,
  ChevronsUpDown,
  FileCheck2,
  GitCompare,
  Home,
  Layers3,
  Moon,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  Users,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

type ShellLayoutProps = {
  children: ReactNode;
};

const navItems = [
  { href: "#overview", label: "Statistics", icon: Activity, active: true },
  { href: "#batches", label: "Batches", icon: FileCheck2 },
  { href: "#candidates", label: "Candidates", icon: GitCompare },
  { href: "#rank-placement", label: "Rank Placement", icon: BarChart3 },
  { href: "#adapters", label: "Adapters", icon: Layers3 },
  { href: "#partners", label: "Partners", icon: Users },
];

export function ShellLayout({ children }: ShellLayoutProps) {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-[280px] border-r border-border bg-[#171311] lg:flex lg:flex-col">
        <div className="flex h-16 items-center gap-3 px-4">
          <div className="grid size-9 place-items-center rounded-lg bg-blue-600 text-white">
            <ShieldAlert size={20} />
          </div>
          <div className="min-w-0">
            <strong className="block truncate text-sm font-semibold">Hagstrust Neo</strong>
            <span className="text-xs text-muted-foreground">Enterprise Console</span>
          </div>
        </div>

        <nav className="grid gap-1 px-3 py-4" aria-label="Primary">
          <p className="px-3 pb-2 text-xs font-medium text-muted-foreground">Platform</p>
          {navItems.map((item) => {
            const Icon = item.icon;

            return (
              <a
                className={cn(
                  "flex h-10 items-center gap-3 rounded-md px-3 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
                  item.active && "bg-muted text-foreground",
                )}
                href={item.href}
                key={item.href}
              >
                <Icon size={18} />
                {item.label}
              </a>
            );
          })}
        </nav>

        <div className="mt-auto grid gap-3 border-t border-border p-4">
          <div className="flex items-center gap-3">
            <div className="grid size-9 place-items-center rounded-lg bg-blue-600 text-sm font-semibold text-white">
              H
            </div>
            <div className="min-w-0 flex-1">
              <strong className="block truncate text-sm">Hagstrust Admin</strong>
              <span className="text-xs text-emerald-400">Network operator</span>
            </div>
            <ChevronsUpDown size={16} className="text-muted-foreground" />
          </div>
          <Button className="justify-start" size="sm" variant="ghost">
            <Moon size={16} />
            Dark theme
          </Button>
        </div>
      </aside>

      <section className="min-h-screen lg:pl-[280px]">
        <header className="sticky top-0 z-10 border-b border-border bg-background/95 px-5 py-4 backdrop-blur">
          <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
            <div className="flex items-center gap-3 text-sm">
              <Button className="lg:hidden" size="icon" variant="ghost">
                <SlidersHorizontal />
              </Button>
              <Home size={16} className="text-muted-foreground" />
              <span className="text-muted-foreground">Enterprise Console</span>
              <ChevronDown size={14} className="text-muted-foreground" />
              <span className="font-medium">Statistics</span>
            </div>

            <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
              <label className="relative w-full sm:w-[360px]">
                <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  className="pl-9"
                  placeholder="Search account, batch, or partner"
                />
              </label>
              <Button variant="secondary">Export review queue</Button>
            </div>
          </div>
        </header>

        <div className="grid gap-6 p-5 xl:p-6">{children}</div>
      </section>
    </main>
  );
}
