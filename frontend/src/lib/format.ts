import type { Usage } from "./types";

export const humanize = (value: string) => value.replaceAll("_", " ");

export function duration(milliseconds: number): string {
  if (milliseconds < 1000) return `${Math.round(milliseconds)} ms`;
  if (milliseconds < 60_000) return `${(milliseconds / 1000).toFixed(1)} s`;
  return `${Math.floor(milliseconds / 60_000)} min ${Math.round((milliseconds % 60_000) / 1000)} s`;
}

/** A missing value is "not reported", which must not look like zero. */
export const reported = (value: number | null | undefined) =>
  value === null || value === undefined ? "not reported" : value.toLocaleString("en-US");

export const cost = (usage: Pick<Usage, "cost_usd">) =>
  usage.cost_usd === null ? "not reported" : `$${usage.cost_usd.toFixed(4)}`;

export const percent = (value: number | null | undefined) =>
  value === null || value === undefined ? "n/a" : `${(value * 100).toFixed(1)}%`;

const ACTIVE = new Set([
  "received",
  "collecting_evidence",
  "analyzing",
  "queued",
  "generating",
  "running",
]);

export const isActive = (status: string) => ACTIVE.has(status);

export type DiffLine = { kind: "add" | "remove" | "hunk" | "context"; text: string };

/** Splits a unified diff into lines, without the two file header lines. */
export function parseDiff(diff: string): DiffLine[] {
  return diff
    .replace(/\n$/, "")
    .split("\n")
    .slice(2)
    .map((text) => ({
      kind: text.startsWith("+")
        ? "add"
        : text.startsWith("-")
          ? "remove"
          : text.startsWith("@@")
            ? "hunk"
            : "context",
      text,
    }));
}
