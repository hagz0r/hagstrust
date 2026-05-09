import type { ReactNode } from "react";

type PanelProps = {
  children: ReactNode;
  id?: string;
  title: string;
  description: string;
  icon?: ReactNode;
  compact?: boolean;
};

export function Panel({
  children,
  id,
  title,
  description,
  icon,
  compact = false,
}: PanelProps) {
  return (
    <section className={`panel${compact ? " compact" : ""}`} id={id}>
      <div className="panel-head">
        <div>
          <h2>{title}</h2>
          <p>{description}</p>
        </div>
        {icon}
      </div>
      {children}
    </section>
  );
}
