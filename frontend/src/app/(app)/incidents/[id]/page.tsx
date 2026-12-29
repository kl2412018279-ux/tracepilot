"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { useAction, useApi, useCan, useSettings } from "@/components/hooks";
import { AuditList, ProviderLabel } from "@/components/shared";
import { Button, Empty, ErrorNote, INPUT, Loaded, PageHeader, Panel, Status, Synthetic, Table, Time } from "@/components/ui";
import { api } from "@/lib/api";
import { humanize, isActive } from "@/lib/format";
import type { AuditEvent, IncidentDetail, InvestigationSummary } from "@/lib/types";

const NEXT_STATUS: Record<string, string[]> = {
  open: ["acknowledged", "resolved"],
  acknowledged: ["resolved", "open"],
  resolved: ["open"],
};
const ACTION: Record<string, string> = { acknowledged: "Acknowledge", resolved: "Resolve", open: "Reopen" };

export default function IncidentPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { act } = useCan();
  const settings = useSettings();
  const [provider, setProvider] = useState("");
  const incident = useApi<IncidentDetail>(`/incidents/${id}`, (d) => d.investigations.some((i) => isActive(i.status)));
  const history = useApi<AuditEvent[]>(`/audit-events?subject_id=${id}`);
  const start = useAction(
    () => api<InvestigationSummary>(`/incidents/${id}/investigations`, "POST", provider ? { provider } : {}),
    (investigation) => router.push(`/investigations/${investigation.id}`),
  );
  const update = useAction((status: string) => api(`/incidents/${id}`, "PATCH", { status }));

  return (
    <Loaded query={incident}>
      {(data) => (
        <>
          <PageHeader title={data.title}>
            {act &&
              NEXT_STATUS[data.status]?.map((status) => (
                <Button key={status} disabled={update.isPending} onClick={() => update.mutate(status)}>
                  {ACTION[status]}
                </Button>
              ))}
          </PageHeader>
          {update.isError && <ErrorNote error={update.error} />}
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="space-y-4 lg:col-span-2">
              <Panel title="Report">
                <div className="mb-3 flex flex-wrap gap-2">
                  <Status value={data.status} />
                  <Status value={data.severity} />
                  {data.is_synthetic && <Synthetic />}
                </div>
                <p className="mb-3 whitespace-pre-wrap">{data.description || "No description."}</p>
                <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
                  <dt className="text-muted">Service</dt>
                  <dd className="font-mono text-xs leading-5">{data.service}</dd>
                  <dt className="text-muted">Window</dt>
                  <dd>
                    <Time value={data.window_start} /> to <Time value={data.window_end} />
                  </dd>
                </dl>
              </Panel>
              <Panel title="Investigations">
                {data.investigations.length === 0 ? (
                  <Empty>Not investigated yet.</Empty>
                ) : (
                  <Table head={["Status", "Provider", "Started", ""]}>
                    {data.investigations.map((row) => (
                      <tr key={row.id}>
                        <td>
                          <Status value={row.status} />
                          {row.failure_category && <span className="ml-2 text-muted">{humanize(row.failure_category)}</span>}
                        </td>
                        <td>
                          <ProviderLabel provider={row.provider} model={row.model} />
                        </td>
                        <td>
                          <Time value={row.created_at} />
                        </td>
                        <td>
                          <Link href={`/investigations/${row.id}`} className="text-link hover:underline">
                            Open
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </Table>
                )}
              </Panel>
            </div>
            <div className="space-y-4">
              <Panel title="Investigate">
                <p className="mb-3 text-muted">
                  Collects logs, metrics, traces and source code with read-only tools, then proposes a cause or abstains.
                </p>
                <label className="mb-3 block">
                  <span className="mb-1 block font-medium">Provider</span>
                  <select value={provider} onChange={(event) => setProvider(event.target.value)} className={INPUT}>
                    <option value="">Server default</option>
                    {settings.data?.providers.map((p) => (
                      <option key={p.name} value={p.name} disabled={!p.configured}>
                        {p.name} {p.is_ai ? "(AI model)" : "(rules, not AI)"} {p.configured ? "" : "– not configured"}
                      </option>
                    ))}
                  </select>
                </label>
                {start.isError && <ErrorNote error={start.error} />}
                <Button
                  primary
                  disabled={!act || start.isPending || data.investigations.some((i) => isActive(i.status))}
                  onClick={() => start.mutate(undefined)}
                >
                  Start investigation
                </Button>
              </Panel>
              <Panel title="History">
                <Loaded query={history}>{(events) => <AuditList events={events} />}</Loaded>
              </Panel>
            </div>
          </div>
        </>
      )}
    </Loaded>
  );
}
