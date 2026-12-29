"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import type { Approval } from "@/lib/types";

import { useAction, useCan } from "./hooks";
import { Button, Dialog, ErrorNote, INPUT } from "./ui";

export function Decision({ approval }: { approval: Approval }) {
  const { review } = useCan();
  const [choice, setChoice] = useState<"approve" | "reject" | null>(null);
  const [reason, setReason] = useState("");
  const [acknowledged, setAcknowledged] = useState(false);
  const decide = useAction(
    (decision: string) =>
      api(`/approvals/${approval.id}/decision`, "POST", {
        decision,
        reason,
        acknowledge_unvalidated: acknowledged,
      }),
    () => setChoice(null),
  );
  if (approval.status !== "pending") return null;
  if (!review) return <p className="text-muted">Waiting for a reviewer. Your role cannot decide.</p>;
  if (approval.requested_by_me)
    return <p className="text-muted">You requested this review, so someone else has to decide.</p>;

  const blocked = choice === "reject" ? !reason.trim() : !approval.validated && !acknowledged;
  return (
    <div className="flex gap-2">
      <Button primary onClick={() => setChoice("approve")}>
        Approve…
      </Button>
      <Button danger onClick={() => setChoice("reject")}>
        Reject…
      </Button>
      {choice && (
        <Dialog title={choice === "approve" ? "Approve this patch?" : "Reject this patch?"} onClose={() => setChoice(null)}>
          <p className="mb-3">
            {choice === "approve"
              ? "Your approval is recorded in the audit trail. TracePilot does not push, merge or deploy anything."
              : "A rejection is final. A new patch can be proposed from the investigation."}
          </p>
          {choice === "approve" && !approval.validated && (
            <label className="mb-3 flex gap-2 rounded bg-warn-bg p-3 text-warn">
              <input type="checkbox" checked={acknowledged} onChange={(event) => setAcknowledged(event.target.checked)} />
              <span>I understand that this patch was never executed or tested.</span>
            </label>
          )}
          <label className="mb-4 block">
            <span className="mb-1 block font-medium">{choice === "approve" ? "Comment (optional)" : "Reason"}</span>
            <textarea rows={3} maxLength={2000} value={reason} onChange={(event) => setReason(event.target.value)} className={INPUT} />
          </label>
          {decide.isError && <ErrorNote error={decide.error} />}
          <div className="mt-3 flex justify-end gap-2">
            <Button onClick={() => setChoice(null)}>Back</Button>
            <Button primary={choice === "approve"} danger={choice === "reject"} disabled={blocked || decide.isPending} onClick={() => decide.mutate(choice)}>
              {choice === "approve" ? "Approve patch" : "Reject patch"}
            </Button>
          </div>
        </Dialog>
      )}
    </div>
  );
}
