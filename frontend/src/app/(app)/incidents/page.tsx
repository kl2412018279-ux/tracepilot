"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { IncidentTable } from "@/components/shared";
import { Button, Empty, INPUT, Loaded, PageHeader, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import type { IncidentPage } from "@/lib/types";

const PAGE = 20;

export default function IncidentsPage() {
  const [filters, setFilters] = useState({ search: "", severity: "", status: "", service: "" });
  const [offset, setOffset] = useState(0);
  const query = useDeferredValue(
    new URLSearchParams([
      ...Object.entries(filters).filter(([, value]) => value),
      ["limit", String(PAGE)],
      ["offset", String(offset)],
    ]).toString(),
  );
  const incidents = useQuery({
    queryKey: ["/incidents", query],
    queryFn: () => api<IncidentPage>(`/incidents?${query}`),
    placeholderData: keepPreviousData,
  });

  const field = (name: keyof typeof filters) => ({
    "aria-label": name,
    value: filters[name],
    className: INPUT,
    onChange: (event: { target: { value: string } }) => {
      setFilters({ ...filters, [name]: event.target.value });
      setOffset(0);
    },
  });

  return (
    <>
      <PageHeader title="Incidents">
        <Link href="/incidents/new" className="rounded border border-line bg-panel px-3 py-1.5 font-medium">
          Report incident
        </Link>
      </PageHeader>
      <Panel title="All incidents">
        <div className="mb-4 grid gap-2 sm:grid-cols-4">
          <input type="search" placeholder="Search title and description" {...field("search")} />
          <input type="search" placeholder="Service" {...field("service")} />
          <select {...field("severity")}>
            <option value="">Any severity</option>
            {["critical", "high", "medium", "low"].map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
          <select {...field("status")}>
            <option value="">Any status</option>
            {["open", "acknowledged", "resolved"].map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
        </div>
        <Loaded query={incidents}>
          {(page) => (
            <>
              {page.items.length ? <IncidentTable incidents={page.items} /> : <Empty>No matching incidents.</Empty>}
              <div className="mt-3 flex items-center justify-between text-muted">
                <span>{page.total} in total</span>
                <span className="flex gap-2">
                  <Button disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>
                    Previous
                  </Button>
                  <Button disabled={offset + PAGE >= page.total} onClick={() => setOffset(offset + PAGE)}>
                    Next
                  </Button>
                </span>
              </div>
            </>
          )}
        </Loaded>
      </Panel>
    </>
  );
}
