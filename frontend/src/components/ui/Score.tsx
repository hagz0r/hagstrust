export function Score({ label, value }: { label: string; value: number }) {
  return (
    <div className="min-w-24 rounded-md border border-border bg-muted/20 px-3 py-2">
      <span className="block text-xs text-muted-foreground">{label}</span>
      <strong className="text-lg leading-tight">{Math.round(value * 100)}%</strong>
    </div>
  );
}
