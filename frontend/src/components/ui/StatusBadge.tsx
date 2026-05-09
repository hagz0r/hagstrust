type StatusBadgeProps = {
  status: string;
  label?: string;
};

export function StatusBadge({ status, label = status }: StatusBadgeProps) {
  return <span className={`status ${status}`}>{label}</span>;
}
