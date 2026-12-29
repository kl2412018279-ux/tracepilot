"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import { type ComponentProps, type ReactNode, useEffect, useRef } from "react";

import { ApiError } from "@/lib/api";
import { humanize, isActive } from "@/lib/format";

type Tone = "good" | "warn" | "bad" | "info" | "neutral";

const TONES: Record<Tone, string> = {
  good: "bg-good-bg text-good",
  warn: "bg-warn-bg text-warn",
  bad: "bg-bad-bg text-bad",
  info: "bg-info-bg text-info",
  neutral: "bg-line text-text",
};

const STATUS_TONES: Record<string, Tone> = {
  open: "warn",
  acknowledged: "info",
  resolved: "good",
  critical: "bad",
  high: "bad",
  medium: "warn",
  hypothesis_formed: "good",
  insufficient_evidence: "warn",
  failed: "bad",
  timed_out: "bad",
  proposed: "info",
  declined: "warn",
  generation_failed: "bad",
  awaiting_review: "warn",
  approved: "good",
  rejected: "bad",
  passed: "good",
  error: "bad",
  timeout: "bad",
  pending: "warn",
  succeeded: "good",
  denied: "bad",
  invalid_arguments: "bad",
  invalid_output: "bad",
  ok: "good",
};

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-block rounded px-1.5 py-0.5 text-xs font-medium whitespace-nowrap ${TONES[tone]}`}>
      {children}
    </span>
  );
}

export function Status({ value }: { value: string }) {
  const active = isActive(value);
  return (
    <Badge tone={active ? "info" : STATUS_TONES[value]}>
      {active && <span aria-hidden className="mr-1 inline-block animate-pulse motion-reduce:animate-none">●</span>}
      {humanize(value)}
    </Badge>
  );
}

export const Synthetic = () => <Badge>synthetic data</Badge>;

export function Button({
  primary,
  danger,
  className = "",
  ...props
}: ComponentProps<"button"> & { primary?: boolean; danger?: boolean }) {
  const look = primary
    ? "border-transparent bg-text text-bg"
    : danger
      ? "border-bad text-bad"
      : "border-line bg-panel";
  return (
    <button
      type="button"
      className={`cursor-pointer rounded border px-3 py-1.5 font-medium hover:opacity-80 disabled:cursor-not-allowed disabled:opacity-50 ${look} ${className}`}
      {...props}
    />
  );
}

export function Panel({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-label={title} className="rounded-lg border border-line bg-panel">
      <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-2">
        <h2 className="font-semibold">{title}</h2>
        {action}
      </header>
      <div className="p-4">{children}</div>
    </section>
  );
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <h1 className="text-xl font-semibold">{title}</h1>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

export const Empty = ({ children }: { children: ReactNode }) => (
  <p className="py-4 text-center text-muted">{children}</p>
);

export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const known = error instanceof ApiError ? error : null;
  return (
    <div role="alert" className="rounded border border-bad bg-bad-bg p-3 text-bad">
      <p>{error instanceof Error ? error.message : "Something went wrong."}</p>
      {known?.correlationId && known.correlationId !== "-" && (
        <p className="text-xs">Correlation ID: {known.correlationId}</p>
      )}
      {onRetry && (
        <Button className="mt-2" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

/** Loading, error and data states of one query. */
export function Loaded<T>({
  query,
  children,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined)
    return (
      <>
        {query.isError && (
          <div className="mb-3">
            <ErrorNote error={new Error("Updating failed. The data below may be out of date.")} onRetry={() => void query.refetch()} />
          </div>
        )}
        {children(query.data)}
      </>
    );
  if (query.isError) return <ErrorNote error={query.error} onRetry={() => void query.refetch()} />;
  return (
    <p role="status" className="py-8 text-center text-muted">
      Loading…
    </p>
  );
}

export function Time({ value }: { value: string }) {
  return (
    <time dateTime={value} title={value} className="whitespace-nowrap" suppressHydrationWarning>
      {new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "medium" })}
    </time>
  );
}

export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => ref.current?.showModal(), []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClose={onClose}
      className="m-auto w-full max-w-lg rounded-lg border border-line bg-panel p-5 text-text"
    >
      <h2 className="mb-3 text-base font-semibold">{title}</h2>
      {children}
    </dialog>
  );
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left [&_td]:border-t [&_td]:border-line [&_td]:px-2 [&_td]:py-2 [&_td]:align-top [&_th]:px-2 [&_th]:pb-2">
        <thead>
          <tr>
            {head.map((label) => (
              <th key={label} scope="col" className="text-xs font-medium whitespace-nowrap text-muted">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const INPUT = "w-full rounded border border-line bg-bg px-2 py-1.5";
