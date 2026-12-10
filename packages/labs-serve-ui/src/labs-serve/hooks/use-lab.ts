import * as React from "react";
import { LocalLabRequestError, serveApi } from "../api";
import type { LocalLab } from "../types";

export type LabState = {
  lab: LocalLab | null;
  error: string | null;
  errorDetails: string | null;
  refreshing: boolean;
  refresh: () => Promise<void>;
  setLab: (lab: LocalLab) => void;
};

export function useLab(): LabState {
  const [lab, setLab] = React.useState<LocalLab | null>(null);
  const [errorDetails, setErrorDetails] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [refreshing, setRefreshing] = React.useState(false);

  const refresh = React.useCallback(async () => {
    setRefreshing(true);
    try {
      const { lab: next } = await serveApi.lab();
      setLab(next);
      setError(null);
      setErrorDetails(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The local Lab couldn’t finish this request. Check its status before trying again.");
      setErrorDetails(err instanceof LocalLabRequestError ? err.diagnostic : null);
    } finally {
      setRefreshing(false);
    }
  }, []);

  React.useEffect(() => {
    void refresh();
  }, [refresh]);

  React.useEffect(() => {
    const status = lab?.runtime_metadata_status;
    if (status !== "pending" && status !== "running") return;
    const timer = window.setTimeout(() => {
      void refresh();
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [lab?.runtime_metadata_status, refresh]);

  // An agent edits the same lab through MCP, so the page keeps reading it back.
  React.useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "hidden") return;
      void refresh();
    }, 4000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  return { lab, error, errorDetails, refreshing, refresh, setLab };
}
