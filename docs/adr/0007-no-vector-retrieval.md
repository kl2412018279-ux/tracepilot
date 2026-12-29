# 0007: No vector retrieval

**Status:** accepted

**Context.** Investigations need exact log lines, spans and code from a known time window.

**Decision.** Tools use filters and substring search. There is no embedding index.

**Alternatives.** Embedding logs and code would help with vague questions over large collections. It
adds a model, an index and a freshness problem, and near matches are weak evidence.

**Consequences.** Results are exact and explainable. Large repositories and similar past incidents
are not covered; that would be a reason to revisit this.
