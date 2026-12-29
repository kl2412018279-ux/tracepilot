"use client";

import Link from "next/link";

import { DemoScenarios } from "@/components/demo";
import { useApi } from "@/components/hooks";
import { AuditList, IncidentTable } from "@/components/shared";
import { Empty, Loaded, PageHeader, Panel, Status } from "@/components/ui";
import type { Dashboard } from "@/lib/types";

export default function DashboardPage() {
  const dashboard = useApi<Dashboard>("/dashboard", (d) => d.investigations_active > 0);
  return (
    <>
      <PageHeader title="Dashboard" />
      <Loaded query={dashboard}>
        {(data) => (
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="space-y-4 lg:col-span-2">
              <dl className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                {(
                  [
                    ["Unresolved incidents", data.incidents_open, "/incidents"],
                    ["Active investigations", data.investigations_active, "/incidents"],
                    ["Awaiting approval", data.approvals_pending, "/approvals"],
                  ] as const
                ).map(([label, value, href]) => (
                  <div key={label} className="rounded-lg border border-line bg-panel p-4">
                    <dt className="text-muted">
                      <Link href={href} className="hover:underline">
                        {label}
                      </Link>
                    </dt>
                    <dd className="text-2xl font-semibold">{value}</dd>
                  </div>
                ))}
              </dl>
              <Panel title="Recent incidents">
                {data.recent_incidents.length ? (
                  <IncidentTable incidents={data.recent_incidents} />
                ) : (
                  <Empty>No incidents yet. Trigger a demo incident to start.</Empty>
                )}
              </Panel>
              <DemoScenarios />
            </div>
            <div className="space-y-4">
              <Panel title="Finished investigations">
                {Object.keys(data.investigations_finished).length ? (
                  <ul className="space-y-2">
                    {Object.entries(data.investigations_finished).map(([status, count]) => (
                      <li key={status} className="flex justify-between">
                        <Status value={status} />
                        <span>{count}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <Empty>None yet.</Empty>
                )}
              </Panel>
              <Panel title="Recent activity">
                <AuditList events={data.recent_activity} />
              </Panel>
            </div>
          </div>
        )}
      </Loaded>
    </>
  );
}
