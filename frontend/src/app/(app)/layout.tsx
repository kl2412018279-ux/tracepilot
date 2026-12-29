import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { Shell } from "@/components/shell";
import { SESSION_COOKIE } from "@/lib/server";

export default async function AppLayout({ children }: { children: ReactNode }) {
  // Only avoids showing an empty page. Every API call is authenticated by the backend.
  if (!(await cookies()).has(SESSION_COOKIE)) redirect("/login");
  return <Shell>{children}</Shell>;
}
