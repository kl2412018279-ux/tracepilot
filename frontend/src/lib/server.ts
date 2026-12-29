import "server-only";

export const API_URL = process.env.TRACEPILOT_API_URL ?? "http://127.0.0.1:8000";
export const SESSION_COOKIE = "tracepilot_session";

/** Synthetic users for the local demo. Their tokens stay on the server. */
export function demoUsers(): { id: string; label: string; role: string; token: string }[] {
  if (process.env.TRACEPILOT_DEMO_MODE !== "true") return [];
  return [
    {
      id: "responder",
      label: "Dana",
      role: "Responder: investigates incidents and requests patches",
      token: process.env.TRACEPILOT_DEMO_RESPONDER_TOKEN ?? "demo-responder-token",
    },
    {
      id: "reviewer",
      label: "Riley",
      role: "Reviewer: also approves or rejects patches of others",
      token: process.env.TRACEPILOT_DEMO_REVIEWER_TOKEN ?? "demo-reviewer-token",
    },
    {
      id: "viewer",
      label: "Vic",
      role: "Viewer: read only",
      token: process.env.TRACEPILOT_DEMO_VIEWER_TOKEN ?? "demo-viewer-token",
    },
  ];
}

/** Browsers send Origin with every state-changing request, so a mismatch means another site. */
export function isSameOrigin(request: Request): boolean {
  const origin = request.headers.get("origin");
  return origin !== null && URL.canParse(origin) && new URL(origin).host === request.headers.get("host");
}
