import { useEffect, useState } from "react";
import { mockApiClient } from "../api/mockClient";
import type { DashboardData, HagstrustApiClient } from "../api/types";

type DashboardState = {
  data: DashboardData | null;
  isLoading: boolean;
  error: string | null;
};

const initialState: DashboardState = {
  data: null,
  isLoading: true,
  error: null,
};

export function useDashboardData(
  client: HagstrustApiClient = mockApiClient,
): DashboardState {
  const [state, setState] = useState<DashboardState>(initialState);

  useEffect(() => {
    let isCurrent = true;

    setState((current) => ({
      data: current.data,
      isLoading: true,
      error: null,
    }));

    client
      .getDashboard()
      .then((data) => {
        if (isCurrent) {
          setState({ data, isLoading: false, error: null });
        }
      })
      .catch((error: unknown) => {
        if (isCurrent) {
          setState({
            data: null,
            isLoading: false,
            error: getErrorMessage(error),
          });
        }
      });

    return () => {
      isCurrent = false;
    };
  }, [client]);

  return state;
}

function getErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }

  return "The dashboard data source returned an unknown error.";
}
