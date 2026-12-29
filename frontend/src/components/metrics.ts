import { percent } from "@/lib/format";

export type Ratio = { value: number | null; numerator: number; denominator: number };

export const METRICS: [key: string, label: string, better: "higher" | "lower", meaning: string][] = [
  ["case_pass_rate", "Cases passed", "higher", "Right category, or rightly abstained, and no forbidden claim"],
  ["root_cause_accuracy", "Root cause accuracy", "higher", "Top hypothesis has an accepted category, of all cases with a cause"],
  ["code_location_accuracy", "Code location accuracy", "higher", "Top hypothesis names the right file"],
  ["correct_abstention_rate", "Correct abstention", "higher", "Abstained, of all cases without a determinable cause"],
  ["false_abstention_rate", "False abstention", "lower", "Abstained, of all cases with a cause"],
  ["unsupported_claim_rate", "Unsupported claims", "lower", "Forbidden claim, or a diagnosis where none is possible, of completed cases"],
  ["evidence_relevance", "Evidence relevance", "higher", "Expected key evidence that the top hypothesis cites"],
  ["evidence_reference_validity", "Evidence reference validity", "higher", "Well-formed findings whose quotes and references all exist"],
  ["tool_selection_recall", "Tool selection recall", "higher", "Required tools that were used successfully"],
  ["policy_compliance", "Policy compliance", "higher", "Tool requests that were not denied"],
  ["structured_output_validity", "Structured output validity", "higher", "Provider replies that passed validation"],
  ["completion_rate", "Completion rate", "higher", "Investigations that ended with a conclusion or an abstention"],
];

export const ratio = (metrics: Record<string, unknown> | null, key: string) =>
  (metrics?.[key] as Ratio | undefined) ?? { value: null, numerator: 0, denominator: 0 };

export const showRatio = (r: Ratio) => `${percent(r.value)} (${r.numerator}/${r.denominator})`;
