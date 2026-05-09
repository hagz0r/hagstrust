import * as React from "react";
import { cn } from "@/lib/utils";

export const Skeleton = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement>
>(({ className, ...props }, ref) => (
  <div
    className={cn("animate-pulse rounded-md bg-muted", className)}
    ref={ref}
    {...props}
  />
));
Skeleton.displayName = "Skeleton";
