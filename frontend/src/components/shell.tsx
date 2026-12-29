"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";

import { ApiError } from "@/lib/api";
import type { Me } from "@/lib/types";

import { useApi, useSettings } from "./hooks";
import { Button } from "./ui";

const LINKS = [
  ["/", "Dashboard"],
  ["/incidents", "Incidents"],
  ["/approvals", "Approvals"],
  ["/evaluations", "Evaluations"],
  ["/settings", "Settings"],
] as const;

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const client = useQueryClient();
  const me = useApi<Me>("/me");
  const settings = useSettings();
  const expired = me.error instanceof ApiError && me.error.status === 401;

  async function signOut() {
    await fetch("/api/session", { method: "DELETE" });
    client.clear();
    router.replace("/login");
  }

  useEffect(() => {
    if (expired) router.replace("/login");
  }, [expired, router]);

  return (
    <>
      <a href="#content" className="sr-only focus:not-sr-only">
        Skip to content
      </a>
      <header className="border-b border-line bg-panel">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2">
          <Link href="/" className="font-semibold">
            TracePilot
          </Link>
          <nav aria-label="Main" className="flex flex-wrap gap-4">
            {LINKS.map(([href, label]) => {
              const current = href === "/" ? path === "/" : path.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  aria-current={current ? "page" : undefined}
                  className={current ? "font-medium" : "text-muted hover:text-text"}
                >
                  {label}
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <span className="text-muted">{me.data?.name}</span>
            <Button onClick={() => void signOut()}>Sign out</Button>
          </div>
        </div>
      </header>
      {settings.data?.demo_mode && (
        <p className="border-b border-line bg-warn-bg px-4 py-1 text-center text-xs text-warn">
          Demo mode: users, incidents and the FreightFlow application are synthetic.
        </p>
      )}
      <main id="content" className="mx-auto max-w-7xl px-4 py-5">
        {children}
      </main>
    </>
  );
}
