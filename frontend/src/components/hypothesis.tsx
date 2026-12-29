"use client";

import { humanize } from "@/lib/format";
import type { Hypothesis, Observation } from "@/lib/types";

import { Badge } from "./ui";

export const EvidenceLink = ({ id }: { id: string }) => (
  <a href={`#evidence-${id}`} className="font-mono text-xs text-link hover:underline">
    {id}
  </a>
);

function Observations({ title, items }: { title: string; items: Observation[] }) {
  return (
    <div>
      <h4 className="mb-1 font-medium">{title}</h4>
      <ul className="space-y-2">
        {items.map((item, index) => (
          <li key={index} className="border-l-2 border-line pl-3">
            <p>
              <span className="text-xs text-muted">Observed in </span>
              <EvidenceLink id={item.evidence_id} />
            </p>
            <code className="block overflow-x-auto font-mono text-xs whitespace-pre-wrap">{item.quote}</code>
            <p>
              <span className="text-xs text-muted">Inferred: </span>
              {item.interpretation}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function HypothesisCard({ hypothesis: h }: { hypothesis: Hypothesis }) {
  return (
    <article className="space-y-3 border-t border-line pt-4 first:border-0 first:pt-0">
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-semibold">{h.title}</h3>
        <Badge>{humanize(h.category)}</Badge>
        <Badge tone="info">confidence estimate {Math.round(h.confidence_estimate * 100)}%, uncalibrated</Badge>
      </header>
      <p className="whitespace-pre-wrap">{h.explanation}</p>
      {h.code_location && (
        <p>
          Code location:{" "}
          <code className="font-mono text-xs">
            {h.code_location.path}:{h.code_location.start_line}
            {h.code_location.end_line !== h.code_location.start_line && `-${h.code_location.end_line}`}
          </code>{" "}
          (<EvidenceLink id={h.code_location.evidence_id} />)
        </p>
      )}
      <Observations title="Supporting evidence" items={h.supporting} />
      {h.contradicting.length > 0 ? (
        <Observations title="Contradicting evidence" items={h.contradicting} />
      ) : (
        <p className="text-muted">No contradicting evidence was reported.</p>
      )}
    </article>
  );
}
