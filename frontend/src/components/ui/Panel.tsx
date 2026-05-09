import type { ReactNode } from "react";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { cn } from "@/lib/utils";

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
    <Card className={cn("overflow-hidden", compact && "h-full")} id={id}>
      <CardHeader className="flex flex-row items-start justify-between gap-4 pb-4">
        <div>
          <CardTitle className="text-base">{title}</CardTitle>
          <CardDescription className="mt-2">{description}</CardDescription>
        </div>
        {icon ? <div className="text-muted-foreground">{icon}</div> : null}
      </CardHeader>
      <CardContent className="pt-0">{children}</CardContent>
    </Card>
  );
}
