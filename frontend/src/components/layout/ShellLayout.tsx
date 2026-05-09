import type { ReactNode } from "react";
import {
  Activity,
  BarChart3,
  FileCheck2,
  GitCompare,
  Layers3,
  Search,
  ShieldAlert,
} from "lucide-react";

type ShellLayoutProps = {
  children: ReactNode;
};

const navItems = [
  { href: "#overview", label: "Overview", icon: Activity, active: true },
  { href: "#batches", label: "Batches", icon: FileCheck2 },
  { href: "#candidates", label: "Candidates", icon: GitCompare },
  { href: "#rank-placement", label: "Rank Placement", icon: BarChart3 },
  { href: "#adapters", label: "Adapters", icon: Layers3 },
];

export function ShellLayout({ children }: ShellLayoutProps) {
  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand">
          <ShieldAlert size={24} />
          <div>
            <strong>Hagstrust</strong>
            <span>Enterprise Console</span>
          </div>
        </div>
        <nav className="nav" aria-label="Primary">
          {navItems.map((item) => {
            const Icon = item.icon;

            return (
              <a
                className={item.active ? "active" : undefined}
                href={item.href}
                key={item.href}
              >
                <Icon size={18} />
                {item.label}
              </a>
            );
          })}
        </nav>
      </aside>

      <section className="content">
        <header className="topbar">
          <div>
            <h1>Global Player Intelligence</h1>
            <p>Batch ingest, fingerprints, linked accounts, and review evidence.</p>
          </div>
          <label className="search">
            <Search size={18} />
            <input placeholder="Search account, batch, or partner" />
          </label>
        </header>

        {children}
      </section>
    </main>
  );
}
