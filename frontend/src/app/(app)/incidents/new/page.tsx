"use client";

import { useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { useAction, useCan } from "@/components/hooks";
import { Button, ErrorNote, INPUT, PageHeader, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import type { Incident } from "@/lib/types";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block font-medium">{label}</span>
      {children}
    </label>
  );
}

export default function NewIncidentPage() {
  const router = useRouter();
  const { me, act } = useCan();
  const create = useAction(
    (body: unknown) => api<Incident>("/incidents", "POST", body),
    (incident) => router.push(`/incidents/${incident.id}`),
  );
  return (
    <>
      <PageHeader title="Report incident" />
      <Panel title="Details">
        <form
          className="max-w-xl space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            const values = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
            const iso = (name: string) => new Date(values[name] ?? "").toISOString();
            create.mutate({ ...values, window_start: iso("window_start"), window_end: iso("window_end") });
          }}
        >
          <Field label="Title">
            <input name="title" required minLength={3} maxLength={200} className={INPUT} />
          </Field>
          <Field label="Description">
            <textarea name="description" maxLength={5000} rows={4} className={INPUT} />
          </Field>
          <div className="grid grid-cols-3 gap-3">
            <Field label="Project">
              <select name="project" className={INPUT}>
                {me?.memberships.filter((m) => !m.is_evaluation).map((m) => <option key={m.project_id}>{m.project}</option>)}
              </select>
            </Field>
            <Field label="Service">
              <input name="service" required maxLength={100} defaultValue="shipment-api" className={INPUT} />
            </Field>
            <Field label="Severity">
              <select name="severity" defaultValue="medium" className={INPUT}>
                {["low", "medium", "high", "critical"].map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Started (local time)">
              <input name="window_start" type="datetime-local" step={1} required className={INPUT} />
            </Field>
            <Field label="Ended (local time)">
              <input name="window_end" type="datetime-local" step={1} required className={INPUT} />
            </Field>
          </div>
          {create.isError && <ErrorNote error={create.error} />}
          <Button type="submit" primary disabled={!act || create.isPending}>
            Report incident
          </Button>
          {me && !act && <p className="text-muted">Your role is read only.</p>}
        </form>
      </Panel>
    </>
  );
}
