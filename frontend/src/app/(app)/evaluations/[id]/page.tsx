"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { useApi } from "@/components/hooks";
import { METRICS, ratio, showRatio } from "@/components/metrics";
import { ProviderLabel } from "@/components/shared";
import { Badge, INPUT, Loaded, PageHeader, Panel, Table, Time } from "@/components/ui";
import { api } from "@/lib/api";
import { duration, humanize, percent, reported } from "@/lib/format";
import type { Comparison, EvaluationDetail, EvaluationPage } from "@/lib/types";

type Scores = {
  passed: boolean;
  abstained: boolean;
  expected_category: string | null;
  category: string | null;
  failure_category: string | null;
  forbidden_claims: string[];
};

function CompareWith({ id }: { id: string }) {
  const [baseline, setBaseline] = useState("");
  const runs = useApi<EvaluationPage>("/evaluations");
  const comparison = useQuery({
    queryKey: ["comparison", id, baseline],
    queryFn: () => api<Comparison>(`/evaluations/${id}/comparison?baseline=${baseline}`),
    enabled: baseline !== "",
  });
  const others = runs.data?.items.filter((r) => r.id !== id && r.finished_at) ?? [];
  return (
    <Panel title="Compare with a baseline">
      <select aria-label="Baseline run" value={baseline} onChange={(e) => setBaseline(e.target.value)} className={INPUT} disabled={!others.length}>
        <option value="">{others.length ? "Choose a run" : "No other finished run"}</option>
        {others.map((run) => (
          <option key={run.id} value={run.id}>
            {new Date(run.created_at).toLocaleString()} · {run.provider}/{run.model} · {run.dataset_version}
          </option>
        ))}
      </select>
      {baseline && (
        <div className="mt-4">
          <Loaded query={comparison}>
            {(data) => (
              <>
                {data.note && <p className="mb-2 rounded bg-warn-bg p-2 text-warn">{data.note}</p>}
                <Table head={["Metric", "Baseline", "This run", ""]}>
                  {data.metrics.map((m) => (
                    <tr key={String(m.metric)}>
                      <td>{humanize(String(m.metric))}</td>
                      <td>{percent(m.baseline as number | null)}</td>
                      <td>{percent(m.candidate as number | null)}</td>
                      <td>{m.regressed ? <Badge tone="bad">regressed</Badge> : null}</td>
                    </tr>
                  ))}
                </Table>
                <p className="mt-3">Regressed cases: {data.regressed_cases.join(", ") || "none"}</p>
                <p>Improved cases: {data.improved_cases.join(", ") || "none"}</p>
              </>
            )}
          </Loaded>
        </div>
      )}
    </Panel>
  );
}

export default function EvaluationRunPage() {
  const { id } = useParams<{ id: string }>();
  const run = useApi<EvaluationDetail>(`/evaluations/${id}`, (d) => !d.finished_at);
  return (
    <Loaded query={run}>
      {(data) => {
        const latency = data.metrics?.model_latency_ms as { median: number; max: number } | undefined;
        return (
          <>
            <PageHeader title="Evaluation run">
              <ProviderLabel provider={data.provider} model={data.model} />
            </PageHeader>
            {data.provider === "deterministic" && (
              <p className="mb-4 rounded bg-warn-bg p-3 text-warn">
                This run used fixed rules, not an AI model. It verifies the workflow and the scoring. It says nothing about
                how well a language model investigates.
              </p>
            )}
            {!data.finished_at && (
              <p role="status" className="mb-4 rounded bg-info-bg p-3 text-info">
                This run has not finished, so there are no metrics. {data.results.length} cases are done.
              </p>
            )}
            <div className="grid gap-4 lg:grid-cols-3">
              <div className="min-w-0 space-y-4 lg:col-span-2">
                {data.metrics && (
                  <Panel title="Metrics">
                    <Table head={["Metric", "Result", "Better", "Meaning"]}>
                      {METRICS.map(([key, label, better, meaning]) => (
                        <tr key={key}>
                          <td className="font-medium">{label}</td>
                          <td className="whitespace-nowrap">{showRatio(ratio(data.metrics, key))}</td>
                          <td>{better}</td>
                          <td className="text-muted">{meaning}</td>
                        </tr>
                      ))}
                    </Table>
                  </Panel>
                )}
                <Panel title={`Cases (${data.results.length})`}>
                  <Table head={["Case", "Expected", "Got", "Result", ""]}>
                    {data.results.map((result) => {
                      const s = result.scores as Scores;
                      return (
                        <tr key={result.case_id}>
                          <td className="font-mono text-xs">{result.case_id}</td>
                          <td>{humanize(s.expected_category ?? "abstain")}</td>
                          <td>
                            {humanize(s.category ?? (s.abstained ? "abstained" : (s.failure_category ?? "none")))}
                            {s.forbidden_claims.length > 0 && <Badge tone="bad">forbidden claim</Badge>}
                          </td>
                          <td>
                            <Badge tone={s.passed ? "good" : "bad"}>{s.passed ? "passed" : "failed"}</Badge>
                          </td>
                          <td>
                            <Link href={`/investigations/${result.investigation_id}`} className="text-link hover:underline">
                              Trace
                            </Link>
                          </td>
                        </tr>
                      );
                    })}
                  </Table>
                </Panel>
              </div>
              <div className="space-y-4">
                <Panel title="Setup">
                  <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
                    <dt className="text-muted">Started</dt>
                    <dd>
                      <Time value={data.created_at} />
                    </dd>
                    <dt className="text-muted">Dataset</dt>
                    <dd>{data.dataset_version}</dd>
                    <dt className="text-muted">Prompt</dt>
                    <dd>{data.prompt_version}</dd>
                    <dt className="text-muted">Median provider time</dt>
                    <dd>{latency ? duration(latency.median) : "–"}</dd>
                    <dt className="text-muted">Tokens in / out</dt>
                    <dd>
                      {reported(data.metrics?.input_tokens as number | null)} /{" "}
                      {reported(data.metrics?.output_tokens as number | null)}
                    </dd>
                  </dl>
                </Panel>
                <CompareWith id={id} />
              </div>
            </div>
          </>
        );
      }}
    </Loaded>
  );
}
