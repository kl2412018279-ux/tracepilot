"use client";

import Link from "next/link";

import { useApi } from "@/components/hooks";
import { ratio, showRatio } from "@/components/metrics";
import { ProviderLabel } from "@/components/shared";
import { Badge, Empty, Loaded, PageHeader, Panel, Table, Time } from "@/components/ui";
import type { EvaluationPage } from "@/lib/types";

export default function EvaluationsPage() {
  const runs = useApi<EvaluationPage>("/evaluations", (page) => page.items.some((r) => !r.finished_at));
  return (
    <>
      <PageHeader title="Evaluations" />
      <Panel title="Runs">
        <p className="mb-4 max-w-3xl text-muted">
          Synthetic cases with known answers, run through the same engine as real investigations. Results of the
          rule-based provider verify the workflow; they do not measure AI quality. Start a run with{" "}
          <code className="font-mono text-xs">make eval</code>.
        </p>
        <Loaded query={runs}>
          {(page) =>
            page.items.length === 0 ? (
              <Empty>No evaluation has been run on this server.</Empty>
            ) : (
              <Table head={["Run", "Provider", "Dataset", "Prompt", "Passed", "Root cause", "Correct abstention", "Unsupported claims"]}>
                {page.items.map((run) => (
                  <tr key={run.id}>
                    <td>
                      <Link href={`/evaluations/${run.id}`} className="text-link hover:underline">
                        <Time value={run.created_at} />
                      </Link>{" "}
                      {!run.finished_at && <Badge tone="warn">not finished</Badge>}
                    </td>
                    <td>
                      <ProviderLabel provider={run.provider} model={run.model} />
                    </td>
                    <td>{run.dataset_version}</td>
                    <td>{run.prompt_version}</td>
                    {["case_pass_rate", "root_cause_accuracy", "correct_abstention_rate", "unsupported_claim_rate"].map((key) => (
                      <td key={key} className="whitespace-nowrap">
                        {showRatio(ratio(run.metrics, key))}
                      </td>
                    ))}
                  </tr>
                ))}
              </Table>
            )
          }
        </Loaded>
      </Panel>
    </>
  );
}
