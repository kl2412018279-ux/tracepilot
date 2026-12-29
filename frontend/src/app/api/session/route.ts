import { NextResponse } from "next/server";

import { API_URL, SESSION_COOKIE, demoUsers, isSameOrigin } from "@/lib/server";

export async function POST(request: Request) {
  if (!isSameOrigin(request)) return NextResponse.json({ message: "Forbidden" }, { status: 403 });
  const body = (await request.json().catch(() => ({}))) as { token?: unknown; demoUser?: unknown };
  const token =
    typeof body.token === "string"
      ? body.token.trim()
      : demoUsers().find((user) => user.id === body.demoUser)?.token;
  if (!token || !/^[\x21-\x7e]{1,500}$/.test(token))
    return NextResponse.json({ message: "Enter a valid access token." }, { status: 400 });
  try {
    const me = await fetch(`${API_URL}/api/v1/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!me.ok) return NextResponse.json({ message: "This token is not valid." }, { status: 401 });
  } catch {
    return NextResponse.json({ message: "The TracePilot API cannot be reached." }, { status: 502 });
  }
  const response = NextResponse.json({ ok: true });
  response.cookies.set(SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: "strict",
    // The local demo runs on plain http.
    secure: request.headers.get("x-forwarded-proto") === "https",
    path: "/",
    maxAge: 60 * 60 * 12,
  });
  return response;
}

export async function DELETE(request: Request) {
  if (!isSameOrigin(request)) return NextResponse.json({ message: "Forbidden" }, { status: 403 });
  const response = NextResponse.json({ ok: true });
  response.cookies.delete(SESSION_COOKIE);
  return response;
}
