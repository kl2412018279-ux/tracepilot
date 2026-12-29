import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { API_URL, SESSION_COOKIE, isSameOrigin } from "@/lib/server";

const failure = (status: number, code: string, message: string) =>
  NextResponse.json({ error: { code, message, correlation_id: "-" } }, { status });

/** Forwards to /api/v1 with the user's credential, which the browser never sees. */
async function forward(request: Request, context: { params: Promise<{ path: string[] }> }) {
  if (request.method !== "GET" && !isSameOrigin(request))
    return failure(403, "cross_origin", "Cross-origin requests are not allowed.");
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return failure(401, "unauthenticated", "Please sign in.");
  const { path } = await context.params;
  if (path.some((segment) => segment === "." || segment === ".."))
    return failure(404, "not_found", "Not found.");
  const target = `${API_URL}/api/v1/${path.map(encodeURIComponent).join("/")}${new URL(request.url).search}`;
  try {
    const response = await fetch(target, {
      method: request.method,
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: request.method === "GET" ? undefined : await request.text(),
      cache: "no-store",
    });
    return new NextResponse(await response.text(), {
      status: response.status,
      headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
    });
  } catch {
    return failure(502, "api_unreachable", "The TracePilot API cannot be reached.");
  }
}

export { forward as GET, forward as PATCH, forward as POST };
