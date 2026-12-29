# 0006: Validation in containers, off by default

**Status:** accepted

**Context.** Tests make a patch more credible, but executing generated code is the most dangerous
thing this system could do.

**Decision.** The default is review-only: nothing is executed. An operator can enable a separate
validator process that runs each phase in a new container: no network, read-only root, unprivileged
user, no capabilities, no mounts, no environment, and limits on memory, processes, time and disk.
Files go in through stdin and results come out through stdout.

**Alternatives.** A subprocess or virtual environment isolates nothing. gVisor or a microVM is
stronger but cannot be assumed on a reviewer's laptop. A hosted sandbox needs an account.

**Consequences.** The boundaries are tested with hostile code. What this does not protect against:

- a kernel or container runtime vulnerability;
- a flaw in the validator itself, whose Docker socket is equivalent to root on the host;
- a test that fakes its own success, since pytest runs next to the code under test.

A passed validation is therefore shown as one fact among others, and a person still decides.
