# 0002: Job queue in PostgreSQL

**Status:** accepted

**Context.** Jobs run for seconds to minutes, are few, and must not be lost or run twice at once.

**Decision.** A `jobs` table, claimed with `FOR UPDATE SKIP LOCKED`. A job is inserted in the same
transaction as its subject. A lease is renewed by a heartbeat and has a token that changes on every
claim; each write first proves that the token is current.

**Alternatives.** Redis with Celery, RQ or similar: well known, but a second stateful service, and a
gap between committing a row and publishing its job. A workflow engine such as Temporal: stronger,
but heavy for three kinds of jobs.

**Consequences.** No lost or orphaned jobs, and crash recovery is testable. Workers poll, which adds
up to half a second of delay. A provider call that was cut off by a crash is made, and paid for, again.
