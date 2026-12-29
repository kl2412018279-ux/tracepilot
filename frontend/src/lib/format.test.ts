import { describe, expect, it } from "vitest";

import { cost, duration, isActive, parseDiff, percent, reported } from "./format";

describe("missing values", () => {
  it("never shows an unreported number as zero", () => {
    expect(reported(null)).toBe("not reported");
    expect(reported(0)).toBe("0");
    expect(cost({ cost_usd: null })).toBe("not reported");
    expect(cost({ cost_usd: 0 })).toBe("$0.0000");
    expect(percent(null)).toBe("n/a");
  });
});

describe("parseDiff", () => {
  it("classifies lines and keeps content that looks like a header", () => {
    const diff = "--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,2 @@\n--- old\n+++ new\n same\n";
    expect(parseDiff(diff).map((l) => l.kind)).toEqual(["hunk", "remove", "add", "context"]);
  });
});

it("formats durations", () => {
  expect(duration(12)).toBe("12 ms");
  expect(duration(1500)).toBe("1.5 s");
  expect(duration(61_000)).toBe("1 min 1 s");
});

it("polls only while work is in progress", () => {
  expect(isActive("analyzing")).toBe(true);
  expect(isActive("hypothesis_formed")).toBe(false);
  expect(isActive("awaiting_review")).toBe(false);
});
