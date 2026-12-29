"use client";

import { useRouter } from "next/navigation";

import { api } from "@/lib/api";
import type { Incident, Scenario } from "@/lib/types";

import { useAction, useApi, useCan } from "./hooks";
import { Button, ErrorNote, Panel } from "./ui";

export function DemoScenarios() {
  const router = useRouter();
  const { act } = useCan();
  const scenarios = useApi<Scenario[]>("/demo/scenarios");
  const trigger = useAction(
    (id: string) => api<Incident>(`/demo/scenarios/${id}/trigger`, "POST"),
    (incident) => router.push(`/incidents/${incident.id}`),
  );
  if (!scenarios.data?.length) return null;
  return (
    <Panel title="Demo incidents">
      <p className="mb-3 text-muted">
        Each button sends real traffic to the synthetic FreightFlow app and opens an incident about it.
      </p>
      {trigger.isError && <ErrorNote error={trigger.error} />}
      <ul className="divide-y divide-line">
        {scenarios.data.map((scenario) => (
          <li key={scenario.id} className="flex items-center justify-between gap-3 py-2">
            <div>
              <p className="font-medium">{scenario.title}</p>
              <p className="text-muted">{scenario.description}</p>
            </div>
            <Button
              disabled={!act || trigger.isPending}
              aria-label={`Trigger: ${scenario.title}`}
              onClick={() => trigger.mutate(scenario.id)}
            >
              {trigger.isPending && trigger.variables === scenario.id ? "Running…" : "Trigger"}
            </Button>
          </li>
        ))}
      </ul>
      {!act && <p className="mt-2 text-muted">Your role is read only.</p>}
    </Panel>
  );
}
