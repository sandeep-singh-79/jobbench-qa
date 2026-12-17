import { useCallback, useEffect, useRef, useState } from "react";
import { api, BatchRunSnapshot, BulkPhaseBPayload, pollUntil } from "../api";

const ACTIVE_BATCH_STATUSES = new Set(["queued", "running"]);

export function useBatchRunner(onBatchFinished?: (snapshot: BatchRunSnapshot) => Promise<void> | void) {
  const [batchRun, setBatchRun] = useState<BatchRunSnapshot | null>(null);
  const [batchBusy, setBatchBusy] = useState(false);
  const [batchError, setBatchError] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const finishedRef = useRef(onBatchFinished);
  finishedRef.current = onBatchFinished;

  const stopPolling = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
  }, []);

  const beginPolling = useCallback(
    async (batchId: number) => {
      stopPolling();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      const done = await pollUntil(
        () => api.getBulkPhaseB(batchId),
        (snap) => !ACTIVE_BATCH_STATUSES.has(snap.status),
        {
          intervalMs: 2000,
          maxAttempts: 600,
          signal: ctrl.signal,
          onTick: (snap) => {
            setBatchRun(snap);
          },
        }
      );
      if (done && !ctrl.signal.aborted) {
        setBatchRun(done);
        await finishedRef.current?.(done);
      }
    },
    [stopPolling]
  );

  const refreshLatestBatch = useCallback(async () => {
    try {
      const latest = await api.getLatestBulkPhaseB();
      if (latest?.id) {
        setBatchRun(latest);
        if (ACTIVE_BATCH_STATUSES.has(latest.status)) {
          void beginPolling(latest.id);
        }
      }
    } catch {
      // Ignore startup errors when server is initializing
    }
  }, [beginPolling]);

  useEffect(() => {
    void refreshLatestBatch();
    return () => stopPolling();
  }, [refreshLatestBatch, stopPolling]);

  const startBatch = useCallback(
    async (payload: BulkPhaseBPayload) => {
      setBatchBusy(true);
      setBatchError("");
      try {
        const snap = await api.startBulkPhaseB(payload);
        setBatchRun(snap);
        if (snap.id && ACTIVE_BATCH_STATUSES.has(snap.status)) {
          void beginPolling(snap.id);
        }
        return snap;
      } catch (err: any) {
        setBatchError(err?.message || "Failed to start batch.");
        throw err;
      } finally {
        setBatchBusy(false);
      }
    },
    [beginPolling]
  );

  const cancelBatch = useCallback(async () => {
    if (!batchRun?.id) return;
    setBatchBusy(true);
    try {
      const snap = await api.cancelBulkPhaseB(batchRun.id);
      setBatchRun(snap);
    } catch (err: any) {
      setBatchError(err?.message || "Failed to cancel batch.");
    } finally {
      setBatchBusy(false);
    }
  }, [batchRun?.id]);

  const isBatchActive = Boolean(batchRun?.id && ACTIVE_BATCH_STATUSES.has(batchRun.status));

  return {
    batchRun,
    batchBusy,
    batchError,
    isBatchActive,
    startBatch,
    cancelBatch,
    refreshLatestBatch,
  };
}
