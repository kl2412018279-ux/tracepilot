"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button, INPUT } from "./ui";

type DemoUser = { id: string; label: string; role: string };

export function SignIn({ demoUsers }: { demoUsers: DemoUser[] }) {
  const router = useRouter();
  const client = useQueryClient();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function signIn(body: { token: string } | { demoUser: string }) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/session", { method: "POST", body: JSON.stringify(body) });
      if (response.ok) {
        client.clear();
        router.replace("/");
        router.refresh();
        return;
      }
      setError(((await response.json()) as { message: string }).message);
    } catch {
      setError("The server cannot be reached.");
    }
    setBusy(false);
  }

  return (
    <main className="mx-auto mt-24 max-w-md px-4">
      <h1 className="text-2xl font-semibold">TracePilot</h1>
      <p className="mb-6 text-muted">Investigate production failures with evidence, not guesswork.</p>
      {error && (
        <p role="alert" className="mb-4 rounded border border-bad bg-bad-bg p-3 text-bad">
          {error}
        </p>
      )}
      {demoUsers.length > 0 && (
        <section aria-label="Demo users" className="mb-6 space-y-2">
          <p className="text-muted">This is a local demo. Sign in as a synthetic user:</p>
          {demoUsers.map((user) => (
            <Button key={user.id} disabled={busy} className="block w-full text-left" onClick={() => void signIn({ demoUser: user.id })}>
              Continue as {user.label}
              <span className="block text-xs font-normal text-muted">{user.role}</span>
            </Button>
          ))}
        </section>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void signIn({ token: String(new FormData(event.currentTarget).get("token")) });
        }}
      >
        <label htmlFor="token" className="mb-1 block font-medium">
          Access token
        </label>
        <div className="flex gap-2">
          <input id="token" name="token" type="password" required autoComplete="off" className={INPUT} />
          <Button type="submit" primary disabled={busy} className="whitespace-nowrap">
            Sign in
          </Button>
        </div>
      </form>
    </main>
  );
}
