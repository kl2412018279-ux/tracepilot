"use client";

import Link from "next/link";

import { useApi } from "@/components/hooks";
import { Badge, Empty, Loaded, PageHeader, Panel, Status, Table, Time } from "@/components/ui";
import type { Approval } from "@/lib/types";

function Rows({ approvals }: { approvals: Approval[] }) {
  return (
    <Table head={["Patch", "Status", "Tests", "Requested", "Decision"]}>
      {approvals.map((approval) => (
        <tr key={approval.id}>
          <td>
            <Link href={`/patches/${approval.patch_id}`} className="font-medium text-link hover:underline">
              {approval.incident_title}
            </Link>
            <p className="text-muted">{approval.patch_summary}</p>
          </td>
          <td>
            <Status value={approval.status} />
          </td>
          <td>
            {approval.validated ? <Badge tone="good">passed in sandbox</Badge> : <Badge tone="warn">never executed</Badge>}
          </td>
          <td>
            {approval.requested_by}
            <br />
            <Time value={approval.requested_at} />
          </td>
          <td>
            {approval.decided_by && approval.decided_at ? (
              <>
                {approval.decided_by}
                {approval.reason && <p>“{approval.reason}”</p>}
                <Time value={approval.decided_at} />
              </>
            ) : (
              <span className="text-muted">open</span>
            )}
          </td>
        </tr>
      ))}
    </Table>
  );
}

export default function ApprovalsPage() {
  const approvals = useApi<Approval[]>("/approvals");
  return (
    <>
      <PageHeader title="Approvals" />
      <Loaded query={approvals}>
        {(all) => {
          const pending = all.filter((a) => a.status === "pending");
          const decided = all.filter((a) => a.status !== "pending");
          return (
            <div className="space-y-4">
              <Panel title="Pending">
                {pending.length ? <Rows approvals={pending} /> : <Empty>Nothing is waiting for a decision.</Empty>}
              </Panel>
              <Panel title="Decided">
                {decided.length ? <Rows approvals={decided} /> : <Empty>No decisions yet.</Empty>}
              </Panel>
            </div>
          );
        }}
      </Loaded>
    </>
  );
}
