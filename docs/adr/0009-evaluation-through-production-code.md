# 0009: Evaluate through the production engine

**Status:** accepted

**Context.** An evaluation script with its own loop measures the script.

**Decision.** Cases run through the same engine, tools and validators, with a frozen snapshot as the
data source. Scoring is mechanical, every metric has a stated denominator, and failures count.

**Alternatives.** A model as judge could rate explanations, but costs money, varies, and needs its own
validation. Live scenarios are realistic but not repeatable.

**Consequences.** Each score links to a real trace. The quality of explanations is not measured.
