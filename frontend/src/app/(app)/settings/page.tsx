"use client";

import { useSettings } from "@/components/hooks";
import { Badge, Loaded, PageHeader, Panel, Table } from "@/components/ui";
import { humanize } from "@/lib/format";

export default function SettingsPage() {
  return (
    <>
      <PageHeader title="Settings" />
      <p className="mb-4 text-muted">
        Read only. These values come from the server&apos;s environment; credentials are never sent to the browser.
      </p>
      <Loaded query={useSettings()}>
        {(data) => (
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="Providers">
              <Table head={["Provider", "Model", "Type", "State"]}>
                {data.providers.map((p) => (
                  <tr key={p.name}>
                    <td>{p.name}</td>
                    <td className="font-mono text-xs">{p.model ?? "–"}</td>
                    <td>{p.is_ai ? "AI model" : "rules, not AI"}</td>
                    <td className="space-x-1">
                      <Badge tone={p.configured ? "good" : "neutral"}>{p.configured ? "configured" : "not configured"}</Badge>
                      {p.is_default && <Badge tone="info">default</Badge>}
                    </td>
                  </tr>
                ))}
              </Table>
              <p className="mt-3 text-muted">
                Cost tracking is {data.cost_tracking ? "on" : "off because no prices are configured"}.
              </p>
            </Panel>
            <Panel title="Patch validation">
              <Badge tone={data.validation_mode === "docker" ? "info" : "warn"}>{humanize(data.validation_mode)}</Badge>
              <p className="mt-2">
                {data.validation_mode === "docker"
                  ? "Candidate patches can be tested in disposable containers without network access."
                  : "Generated code is never executed on this server. Patches can only be reviewed."}
              </p>
            </Panel>
            <Panel title="Investigation limits">
              <Table head={["Limit", "Value"]}>
                {Object.entries(data.limits).map(([name, value]) => (
                  <tr key={name}>
                    <td>{humanize(name)}</td>
                    <td>{value === null ? "not set" : Number(value).toLocaleString("en-US")}</td>
                  </tr>
                ))}
              </Table>
            </Panel>
            <Panel title="GitHub">
              <Badge>not implemented</Badge>
              <p className="mt-2">TracePilot cannot push, open pull requests, merge or deploy.</p>
            </Panel>
          </div>
        )}
      </Loaded>
    </>
  );
}
