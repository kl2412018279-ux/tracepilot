import type { ErrorResponse } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly correlationId?: string,
  ) {
    super(message);
  }
}

/** Calls the backend through this app's own server, which adds the credential. */
export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/backend${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network", "The TracePilot server cannot be reached.");
  }
  if (response.ok) return (await response.json()) as T;
  const error = (await response.json().catch(() => null)) as ErrorResponse | null;
  throw new ApiError(
    response.status,
    error?.error.code ?? "unknown",
    error?.error.message ?? `Request failed with status ${response.status}.`,
    error?.error.correlation_id,
  );
}
