import { useCallback, useEffect, useState } from "react";
import { apiClient, ApiError } from "@/api/client";
import type { CurrentUser } from "@/api/types";

export type AuthState =
  | { status: "loading"; user: null }
  | { status: "anonymous"; user: null }
  | { status: "authenticated"; user: CurrentUser };

export function useCurrentUser(): AuthState & { refetch: () => void } {
  const [state, setState] = useState<AuthState>({ status: "loading", user: null });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    apiClient
      .getCurrentUser(controller.signal)
      .then((user) => {
        if (controller.signal.aborted) return;
        setState({ status: "authenticated", user });
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        if (cause instanceof ApiError && cause.status === 401) {
          setState({ status: "anonymous", user: null });
          return;
        }
        console.error("[useCurrentUser] unexpected error:", cause);
        setState({ status: "anonymous", user: null });
      });

    return () => controller.abort();
  }, [tick]);

  const refetch = useCallback(() => setTick((n) => n + 1), []);

  return { ...state, refetch };
}
