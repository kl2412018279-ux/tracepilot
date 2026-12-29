"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useEffect, useRef } from "react";

import { api } from "@/lib/api";
import type { Me, SettingsInfo } from "@/lib/types";

/**
 * `refreshWhile` keeps polling for as long as it returns true for the latest data. When it stops,
 * related queries on the page, such as the audit trail, are reloaded once.
 */
export function useApi<T>(path: string, refreshWhile?: (data: T) => boolean) {
  const client = useQueryClient();
  const wasPolling = useRef(false);
  const query = useQuery({
    queryKey: [path],
    queryFn: () => api<T>(path),
    refetchInterval: (query) => {
      const data = query.state.data;
      return data !== undefined && refreshWhile?.(data) ? 1000 : false;
    },
  });
  const polling = query.data !== undefined && Boolean(refreshWhile?.(query.data));
  useEffect(() => {
    if (wasPolling.current && !polling) void client.invalidateQueries();
    wasPolling.current = polling;
  }, [polling, client]);
  return query;
}

/** Runs a change and then reloads everything on the page. */
export function useAction<Input, Output>(
  run: (input: Input) => Promise<Output>,
  onSuccess?: (output: Output) => void,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSuccess: async (output) => {
      onSuccess?.(output);
      await client.invalidateQueries();
    },
  });
}

export const useSettings = () => useApi<SettingsInfo>("/settings");

/** Only decides what to show. The API enforces permissions itself. */
export function useCan() {
  const me = useApi<Me>("/me").data;
  const roles = new Set(me?.memberships.filter((m) => !m.is_evaluation).map((m) => m.role));
  return {
    me,
    act: roles.has("responder") || roles.has("reviewer"),
    review: roles.has("reviewer"),
  };
}
