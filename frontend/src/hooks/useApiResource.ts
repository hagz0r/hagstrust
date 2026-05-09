import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";

export type ResourceState<T> = {
  data: T | null;
  isLoading: boolean;
  error: string | null;
};

export type ResourceController<T> = ResourceState<T> & {
  refetch: () => void;
};

function describeError(cause: unknown): string {
  if (cause instanceof ApiError) {
    const prefix = cause.status > 0 ? `HTTP ${cause.status}` : "Network";
    return `${prefix}: ${cause.message}`;
  }
  if (cause instanceof Error) return cause.message;
  return "Unexpected error.";
}

export function useApiResource<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  deps: ReadonlyArray<unknown>,
): ResourceController<T> {
  const [state, setState] = useState<ResourceState<T>>({
    data: null,
    isLoading: true,
    error: null,
  });
  const [tick, setTick] = useState(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    const controller = new AbortController();
    setState((prev) => ({ data: prev.data, isLoading: true, error: null }));

    fetcherRef
      .current(controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setState({ data, isLoading: false, error: null });
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setState({ data: null, isLoading: false, error: describeError(cause) });
      });

    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);

  const refetch = useCallback(() => setTick((value) => value + 1), []);

  return { ...state, refetch };
}

export type LazyResourceState<T> = ResourceState<T> & {
  run: () => Promise<T | null>;
  reset: () => void;
};

export function useLazyAction<TArgs, T>(
  action: (args: TArgs, signal: AbortSignal) => Promise<T>,
): {
  state: ResourceState<T>;
  run: (args: TArgs) => Promise<T | null>;
  reset: () => void;
} {
  const [state, setState] = useState<ResourceState<T>>({
    data: null,
    isLoading: false,
    error: null,
  });
  const controllerRef = useRef<AbortController | null>(null);
  const actionRef = useRef(action);
  actionRef.current = action;

  useEffect(() => () => controllerRef.current?.abort(), []);

  const run = useCallback(async (args: TArgs): Promise<T | null> => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;

    setState({ data: null, isLoading: true, error: null });
    try {
      const data = await actionRef.current(args, controller.signal);
      if (controller.signal.aborted) return null;
      setState({ data, isLoading: false, error: null });
      return data;
    } catch (cause: unknown) {
      if (cause instanceof DOMException && cause.name === "AbortError") return null;
      setState({ data: null, isLoading: false, error: describeError(cause) });
      return null;
    }
  }, []);

  const reset = useCallback(() => {
    controllerRef.current?.abort();
    setState({ data: null, isLoading: false, error: null });
  }, []);

  return { state, run, reset };
}
