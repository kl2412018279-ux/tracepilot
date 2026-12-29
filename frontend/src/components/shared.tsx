"use client";

import Link from "next/link";

import { cost, duration, humanize, reported } from "@/lib/format";
import type { AuditEvent, Incident, Usage } from "@/lib/types";

import { Badge, Empty, Status, Synthetic, Table, Time } from "./ui";

export function IncidentTable({ incidents }: { incidents: Incident[] }) {
  return (
    <Table head={["Incident", "Service", "Severity", "Status", "Latest investigation", "Created"]}>
      {incidents.map((incident) => (
        <tr key={incident.id}>
          <td>
            <Link href={`/incidents/${incident.id}`} className="font-medium text-link hover:underline">
              {incident.title}
            </Link>{" "}
            {incident.is_synthetic && <Synthetic />}
          </td>
          <td className="font-mono text-xs whitespace-nowrap">{incident.service}</td>
          <td>
            <Status value={incident.severity} />
          </td>
          <td>
            <Status value={incident.status} />
          </td>
          <td>
            {incident.latest_investigation ? (
              <Status value={incident.latest_investigation.status} />
            ) : (
              <span className="text-muted">none</span>
            )}
          </td>
          <td>
            <Time value={incident.created_at} />
          </td>
        </tr>
      ))}
    </Table>
  );
}

export function AuditList({ events }: { events: AuditEvent[] }) {
  if (events.length === 0) return <Empty>Nothing recorded yet.</Empty>;
  return (
    <ul className="space-y-2">
      {events.map((event) => (
        <li key={event.id} className="flex flex-wrap justify-between gap-x-3">
          <span>
            <span className="font-medium">{humanize(event.action.replace(".", ": "))}</span>{" "}
            <span className="text-muted">by {event.actor.replace(/^user:/, "")}</span>
          </span>
          <span className="text-xs text-muted">
            <Time value={event.created_at} />
          </span>
        </li>
      ))}
    </ul>
  );
}

export function ProviderLabel({ provider, model }: { provider: string; model: string }) {
  return (
    <span>
      <span className="font-mono text-xs">
        {provider}/{model}
      </span>{" "}
      {provider === "deterministic" && <Badge tone="warn">rules, not AI</Badge>}
    </span>
  );
}

export function UsageList({ usage }: { usage: Usage }) {
  const rows = [
    ["Provider calls", `${usage.calls}${usage.failed_calls ? ` (${usage.failed_calls} unsuccessful)` : ""}`],
    ["Input tokens", reported(usage.input_tokens)],
    ["Output tokens", reported(usage.output_tokens)],
    ["Cost", cost(usage)],
    ["Provider time", duration(usage.latency_ms)],
  ];
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted">{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
