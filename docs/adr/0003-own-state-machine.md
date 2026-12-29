# 0003: Own loop instead of an agent framework

**Status:** accepted

**Context.** The loop is: ask, check, run tools, store, repeat. The checks and the stored state are
the point of the project.

**Decision.** Write the loop in one module and keep all state in PostgreSQL. The context is rebuilt
from the database for every request.

**Alternatives.** LangGraph offers graphs, checkpoints and human interrupts, but it would keep a
second copy of the state and hide the checks that matter here. Keeping a growing chat transcript is
usual, but harder to resume, and old untrusted text stays in it.

**Consequences.** The full control flow can be read in one file, and any provider can be used. Each
request repeats the evidence, so input tokens grow with the number of turns, and prompt caching is
not used.
