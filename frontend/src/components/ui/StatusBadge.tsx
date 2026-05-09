import { Badge } from "@/components/ui/badge";

type StatusBadgeProps = {
  status: string;
  label?: string;
};

export function StatusBadge({ status, label = status }: StatusBadgeProps) {
  const variant =
    status === "completed" || status === "low" || status === "healthy"
      ? "success"
      : status === "processing" || status === "review" || status === "degraded"
        ? "warning"
        : status === "failed" || status === "high" || status === "offline"
          ? "destructive"
          : "secondary";

  return (
    <Badge className="uppercase" variant={variant}>
      {label}
    </Badge>
  );
}
