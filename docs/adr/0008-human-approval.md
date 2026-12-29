# 0008: A second person approves, and nothing happens after that

**Status:** accepted

**Context.** "Approved" must mean that a person read this exact patch.

**Decision.** An approval belongs to a content hash. The requester cannot decide, which a database
constraint enforces too. A patch whose latest validation did not pass cannot be submitted. One that
was never executed can be approved only with an explicit acknowledgement, which is recorded.

**Alternatives.** Approving automatically after passing tests would trust results that generated code
can influence. Self-approval would make the step a formality.

**Consequences.** The demo needs two users. Approval has no external effect today; a later GitHub
integration must ask separately.
