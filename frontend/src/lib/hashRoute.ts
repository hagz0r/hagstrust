import { useEffect, useState } from "react";

export type ViewId =
  | "analyze"
  | "heatmap"
  | "adapters"
  | "batches"
  | "candidates"
  | "embeddings"
  | "neighbors"
  | "audit"
  | "identify";

export const DEFAULT_VIEW: ViewId = "analyze";
const VALID_VIEWS: readonly ViewId[] = [
  "analyze",
  "heatmap",
  "adapters",
  "batches",
  "candidates",
  "embeddings",
  "neighbors",
  "audit",
  "identify",
];

function readHash(): ViewId {
  const raw = window.location.hash.replace(/^#/, "").trim();
  return VALID_VIEWS.includes(raw as ViewId) ? (raw as ViewId) : DEFAULT_VIEW;
}

export function useHashRoute(): [ViewId, (view: ViewId) => void] {
  const [view, setViewState] = useState<ViewId>(() =>
    typeof window === "undefined" ? DEFAULT_VIEW : readHash(),
  );

  useEffect(() => {
    const onChange = () => setViewState(readHash());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const setView = (next: ViewId) => {
    if (window.location.hash.replace(/^#/, "") === next) return;
    window.location.hash = next;
  };

  return [view, setView];
}
