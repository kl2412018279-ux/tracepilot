"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { Decision } from "@/components/decision";
import { useAction, useApi, useCan } from "@/components/hooks";
import { AuditList, ProviderLabel, UsageList } from "@/components/shared";
import { Badge, Button, Empty, ErrorNote, Loaded, PageHeader, Panel, Status, Time } from "@/components/ui";
import { api } from "@/lib/api";
import { duration, humanize, isActive, parseDiff } from "@/lib/format";
import type { AuditEvent, Patch, Validation } from "@/lib/types";

const LINE = { add: "bg-good-bg text-good", remove: "bg-bad-bg text-bad", hunk: "text-info", context: "" };

function Diff({ diff }: { diff: string }) {
  return (
    <pre tabIndex={0} className="overflow-x-auto rounded bg-bg py-2 font-mono text-xs">
      {parseDiff(diff).map((line, index) => (
        <span key={index} className={`block min-w-max px-3 ${LINE[line.kind]}`}>
          {line.text || " "}
        </span>
      ))}
    </pre>
  );
}

/** Independent facts, shown side by side so that none is mistaken for another. */
function Facts({ patch }: { patch: Patch }) {
  const { facts } = patch;
  const rows: [string, boolean][] = [
    ["Patch generated", facts.generated],
    ["Applied in a sandbox", facts.applied_in_sandbox],
    ["Tests executed", facts.tests_executed],
    ["Tests passed as expected", facts.tests_passed],
    ["Approved by a person", facts.human_approved],
    ["Pushed, merged or deployed", facts.external_action_completed],
  ];
  return (
    <ul className="space-y-1">
      {rows.map(([label, value]) => (
        <li key={label} className="flex justify-between gap-3">
          <span>{label}</span>
          <Badge tone={value ? "good" : "neutral"}>{value ? "yes" : "no"}</Badge>
        </li>
      ))}
    </ul>
  );
}

function ValidationRun({ run }: { run: Validation }) {
  return (
    <article className="space-y-3 border-t border-line pt-4 first:border-0 first:pt-0">
      <p className="flex flex-wrap items-center gap-2">
        <Status value={run.status} />
        <Time value={run.created_at} />
        {run.cleanup_ok === false && <Badge tone="bad">cleanup failed</Badge>}
      </p>
      {run.detail && <p>{run.detail}</p>}
      {run.test_runs.map((test) => (
        <details key={test.seq} className="rounded border border-line p-3">
          <summary className="cursor-pointer">
            <Badge tone={test.met_expectation ? "good" : "bad"}>{test.met_expectation ? "as expected" : "unexpected"}</Badge>{" "}
            <span className="font-medium">{humanize(test.phase)}</span>: expected {test.expected}, got {test.outcome} (
            {test.tests_passed} passed, {test.tests_failed} failed, {duration(test.duration_ms)})
          </summary>
          <p className="mt-2 font-mono text-xs">
            $ {test.command} → exit code {test.exit_code ?? "none"}
          </p>
          <pre tabIndex={0} className="mt-2 max-h-96 overflow-auto rounded bg-bg p-3 font-mono text-xs">
            {test.output || "(no output)"}
          </pre>
        </details>
      ))}
      {Object.keys(run.isolation).length > 0 && (
        <details>
          <summary className="cursor-pointer text-muted">Isolation settings</summary>
          <pre className="mt-1 font-mono text-xs">{JSON.stringify(run.isolation, null, 2)}</pre>
        </details>
      )}
    </article>
  );
}

export default function PatchPage() {
  const { id } = useParams<{ id: string }>();
  const { act } = useCan();
  const patch = useApi<Patch>(
    `/patches/${id}`,
    (d) => isActive(d.status) || d.validations.some((v) => isActive(v.status)),
  );
  const audit = useApi<AuditEvent[]>(`/audit-events?subject_id=${id}`);
  const validate = useAction(() => api(`/patches/${id}/validations`, "POST"));
  const submit = useAction(() => api(`/patches/${id}/approval-requests`, "POST"));

  return (
    <Loaded query={patch}>
      {(data) => {
        const reviewOnly = data.validation_mode === "review_only";
        const latest = data.validations[0];
        const running = latest !== undefined && isActive(latest.status);
        const reviewable = data.status === "proposed" && (!latest || latest.status === "passed");
        return (
          <>
            <PageHeader title={`Patch: ${data.incident_title}`}>
              <Status value={data.status} />
              <Link href={`/investigations/${data.investigation_id}`} className="text-link hover:underline">
                Investigation
              </Link>
            </PageHeader>
            <div className="grid gap-4 lg:grid-cols-3">
              <div className="min-w-0 space-y-4 lg:col-span-2">
                <Panel title="Proposal">
                  {isActive(data.status) ? (
                    <p role="status">Preparing a candidate patch…</p>
                  ) : data.failure_detail ? (
                    <p>
                      {data.status === "declined" ? "No patch is proposed: " : "Generation failed: "}
                      {data.failure_detail}
                    </p>
                  ) : (
                    <div className="space-y-3">
                      <p className="font-medium">{data.summary}</p>
                      <p className="whitespace-pre-wrap">{data.rationale}</p>
                      {data.limitations.length > 0 && (
                        <div>
                          <h3 className="font-medium">Known limitations</h3>
                          <ul className="list-disc pl-5">
                            {data.limitations.map((item) => (
                              <li key={item}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </Panel>
                {data.files.map((file) => (
                  <Panel
                    key={file.path}
                    title={file.path}
                    action={
                      <span className="flex gap-2 text-xs">
                        <Badge>{humanize(file.role)}</Badge>
                        <span className="text-good">+{file.additions}</span>
                        <span className="text-bad">−{file.deletions}</span>
                      </span>
                    }
                  >
                    <Diff diff={file.diff} />
                  </Panel>
                ))}
                {data.facts.generated && (
                  <Panel title="Validation">
                    {reviewOnly && (
                      <p className="mb-3 rounded bg-warn-bg p-3 text-warn">
                        Review-only mode: this server never executes generated code. Judge this patch by reading it.
                      </p>
                    )}
                    {data.validations.length ? (
                      <div className="space-y-4">
                        {data.validations.map((run) => (
                          <ValidationRun key={run.id} run={run} />
                        ))}
                      </div>
                    ) : (
                      <Empty>This patch has not been executed.</Empty>
                    )}
                  </Panel>
                )}
              </div>
              <div className="space-y-4">
                <Panel title="What has happened">
                  <Facts patch={data} />
                </Panel>
                <Panel title="Actions">
                  <div className="space-y-3">
                    {data.status === "proposed" && act && (
                      <div className="flex flex-wrap gap-2">
                        {!reviewOnly && (
                          <Button disabled={running || validate.isPending} onClick={() => validate.mutate(undefined)}>
                            {running ? "Validating…" : "Run tests in sandbox"}
                          </Button>
                        )}
                        <Button primary disabled={!reviewable || submit.isPending} onClick={() => submit.mutate(undefined)}>
                          Request approval
                        </Button>
                      </div>
                    )}
                    {data.status === "proposed" && latest && !running && latest.status !== "passed" && (
                      <p className="text-muted">Approval cannot be requested because the latest validation did not pass.</p>
                    )}
                    {validate.isError && <ErrorNote error={validate.error} />}
                    {submit.isError && <ErrorNote error={submit.error} />}
                    {data.approvals.map((approval) => (
                      <div key={approval.id} className="space-y-2">
                        <p>
                          <Status value={approval.status} /> requested by {approval.requested_by}
                        </p>
                        {approval.decided_by && (
                          <p>
                            Decided by {approval.decided_by}
                            {approval.reason && `: ${approval.reason}`}
                            {approval.acknowledged_unvalidated && " (acknowledged as never executed)"}
                          </p>
                        )}
                        <Decision approval={approval} />
                      </div>
                    ))}
                    {data.status === "approved" && (
                      <p className="text-muted">
                        Approval is where TracePilot stops. Applying the diff to a repository is up to you.
                      </p>
                    )}
                    {!act && data.approvals.length === 0 && <p className="text-muted">Your role is read only.</p>}
                  </div>
                </Panel>
                <Panel title="Provider">
                  <p className="mb-2">
                    <ProviderLabel provider={data.provider} model={data.model} />
                  </p>
                  <UsageList usage={data.usage} />
                </Panel>
                <Panel title="Audit trail">
                  <Loaded query={audit}>{(events) => <AuditList events={events} />}</Loaded>
                </Panel>
              </div>
            </div>
          </>
        );
      }}
    </Loaded>
  );
}
