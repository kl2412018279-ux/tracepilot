import type { Metadata } from "next";

import { SignIn } from "@/components/sign-in";
import { demoUsers } from "@/lib/server";

export const metadata: Metadata = { title: "Sign in" };
export const dynamic = "force-dynamic";

export default function LoginPage() {
  // Tokens are deliberately left out: everything passed here reaches the browser.
  return <SignIn demoUsers={demoUsers().map(({ id, label, role }) => ({ id, label, role }))} />;
}
