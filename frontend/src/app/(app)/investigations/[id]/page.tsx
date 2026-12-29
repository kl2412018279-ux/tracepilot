"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { useAction, useApi, useCan } from "@/components/hooks";
import { EvidenceLink, HypothesisCard } from "@/components/hypothesis";
import { ProviderLabel, UsageList } from "@/components/shared";
import { Badge, Button, Empty, ErrorNote, Loaded, PageHeader, Panel, Status, Synthetic, Table, Time } from "@/components/ui";
import { api } from "@/lib/api";
import { duration, humanize, isActive, reported } from "@/lib/format";
import type { Evidence, Investigation, Patch } from "@/lib/types";

function List({ items }: { items: string[] }) {
  return (
    <ul className="list-disc space-y-1 pl-5">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

function Conclusion({ data }: { data: Investigation }) {
  if (isActive(data.status))
    return (
      <p role="status" className="py-4 text-center text-muted">
        Working: {humanize(data.status)}. {data.evidence.length} evidence items so far.
      </p>
    );
  if (data.failure_category)
    return (
      <div role="alert" className="rounded border border-bad bg-bad-bg p-3 text-bad">
        <p className="font-medium">No conclusion: {humanize(data.failure_category)}</p>
        <p>{data.failure_detail}</p>
        <p>Evidence collected before the failure is kept below. You can start a new investigation from the incident.</p>
      </div>
    );
  if (data.status === "cancelled") return <Empty>Cancelled before a conclusion was reached.</Empty>;
  return (
    <div className="space-y-4">
      {data.status === "insufficient_evidence" && (
        <p className="rounded bg-warn-bg p-3 font-medium text-warn">
          The evidence does not support a root cause, so none is given.
        </p>
      )}
      <p>{data.summary}</p>
      {data.hypotheses.map((hypothesis) => (
        <HypothesisCard key={hypothesis.rank} hypothesis={hypothesis} />
      ))}
    </div>
  );
}

function EvidenceItem({ item }: { item: Evidence }) {
  return (
    <details id={`evidence-${item.ref}`} className="scroll-mt-4 border-t border-line py-2 first:border-0 target:bg-info-bg" open={item.kind !== "source"}>
      <summary className="cursor-pointer">
        <span className="font-mono text-xs">{item.ref}</span> <Badge>{item.kind}</Badge>{" "}
        <span className="font-medium">{item.title}</span> {item.truncated && <Badge tone="warn">truncated</Badge>}{" "}
        {item.redactions > 0 && <Badge tone="info">{item.redactions} redacted</Badge>}{" "}
        {item.instruction_like && <Badge tone="bad">contains instruction-like text</Badge>}
      </summary>
      <pre tabIndex={0} className="mt-2 max-h-80 overflow-auto rounded bg-bg p-3 font-mono text-xs">
        {item.content}
      </pre>
    </details>
  );
}

export default function InvestigationPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { act } = useCan();
  const investigation = useApi<Investigation>(`/investigations/${id}`, (d) => isActive(d.status));
  const cancel = useAction(() => api(`/investigations/${id}/cancel`, "POST"));
  const propose = useAction(
    () => api<Patch>(`/investigations/${id}/patches`, "POST"),
    (patch) => router.push(`/patches/${patch.id}`),
  );

  return (
    <Loaded query={investigation}>
      {(data) => {
        const uncertain = [
          ...new Set([...data.missing_information, ...data.hypotheses.flatMap((h) => h.missing_information)]),
        ];
        return (
          <>
            <PageHeader title={`Investigation: ${data.incident.title}`}>
              <Status value={data.status} />
              {data.incident.is_synthetic && <Synthetic />}
              <Link href={`/incidents/${data.incident_id}`} className="text-link hover:underline">
                Incident
              </Link>
              {act && isActive(data.status) && (
                <Button danger disabled={cancel.isPending} onClick={() => cancel.mutate(undefined)}>
                  Cancel
                </Button>
              )}
            </PageHeader>
            {cancel.isError && <ErrorNote error={cancel.error} />}
            <div className="grid gap-4 lg:grid-cols-3">
              <div className="min-w-0 space-y-4 lg:col-span-2">
                <Panel title={data.hypotheses.length > 1 ? "Competing hypotheses" : "Conclusion"}>
                  <Conclusion data={data} />
                </Panel>
                {uncertain.length > 0 && (
                  <Panel title="What remains uncertain">
                    <List items={uncertain} />
                  </Panel>
                )}
                <Panel title={`Evidence (${data.evidence.length})`}>
                  {data.evidence.length ? (
                    data.evidence.map((item) => <EvidenceItem key={item.id} item={item} />)
                  ) : (
                    <Empty>Nothing collected yet.</Empty>
                  )}
                </Panel>
                <Panel title={`Tool executions (${data.tool_executions.length})`}>
                  {data.tool_executions.length ? (
                    <Table head={["#", "Tool", "Arguments", "Result", "Time"]}>
                      {data.tool_executions.map((run) => (
                        <tr key={run.seq}>
                          <td>{run.seq}</td>
                          <td className="font-mono text-xs">{run.tool}</td>
                          <td className="font-mono text-xs break-all">{JSON.stringify(run.arguments)}</td>
                          <td>
                            <Status value={run.status} /> {run.evidence_ref && <EvidenceLink id={run.evidence_ref} />}
                            {run.detail && <p className="text-xs text-muted">{run.detail}</p>}
                          </td>
                          <td className="whitespace-nowrap">{duration(run.duration_ms)}</td>
                        </tr>
                      ))}
                    </Table>
                  ) : (
                    <Empty>No tools were run yet.</Empty>
                  )}
                </Panel>
                <Panel title={`Provider calls (${data.model_calls.length})`}>
                  {data.model_calls.length ? (
                    <Table head={["Status", "Attempt", "Tokens in / out", "Time", "Detail"]}>
                      {data.model_calls.map((call) => (
                        <tr key={call.created_at}>
                          <td>
                            <Status value={call.status} />
                          </td>
                          <td>{call.attempt}</td>
                          <td>
                            {reported(call.input_tokens)} / {reported(call.output_tokens)}
                          </td>
                          <td>{call.latency_ms === null ? "–" : duration(call.latency_ms)}</td>
                          <td className="text-xs text-muted">{call.detail}</td>
                        </tr>
                      ))}
                    </Table>
                  ) : (
                    <Empty>No calls yet.</Empty>
                  )}
                </Panel>
              </div>
              <div className="space-y-4">
                <Panel title="Next steps">
                  {data.recommended_next_steps.length ? <List items={data.recommended_next_steps} /> : <Empty>None suggested.</Empty>}
                  {data.outcome === "likely_root_cause" && !data.patches.some((p) => p.status !== "generation_failed") && (
                    <div className="mt-4 border-t border-line pt-4">
                      <p className="mb-2 text-muted">
                        Prepares a candidate diff and a regression test for review. Nothing is changed in any repository.
                      </p>
                      <Button primary disabled={!act || propose.isPending} onClick={() => propose.mutate(undefined)}>
                        Propose patch
                      </Button>
                    </div>
                  )}
                  {propose.isError && <ErrorNote error={propose.error} />}
                  {data.patches.map((patch) => (
                    <p key={patch.id} className="mt-3">
                      <Link href={`/patches/${patch.id}`} className="text-link hover:underline">
                        Patch proposal
                      </Link>{" "}
                      <Status value={patch.status} />
                    </p>
                  ))}
                </Panel>
                <Panel title="Provider">
                  <p className="mb-2">
                    <ProviderLabel provider={data.provider} model={data.model} />
                  </p>
                  <p className="mb-3 text-muted">Prompt version {data.prompt_version}</p>
                  <UsageList usage={data.usage} />
                </Panel>
                <Panel title="Timeline">
                  <ol className="space-y-3">
                    {data.events.map((event) => (
                      <li key={event.seq} className="border-l-2 border-line pl-3">
                        <p className="break-words">{event.message}</p>
                        <p className="text-xs text-muted">
                          {event.to_status && `${humanize(event.to_status)} · `}
                          <Time value={event.created_at} />
                        </p>
                      </li>
                    ))}
                  </ol>
                </Panel>
              </div>
            </div>
          </>
        );
      }}
    </Loaded>
  );
}
