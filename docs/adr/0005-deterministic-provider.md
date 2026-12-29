# 0005: Rule-based provider as the default

**Status:** accepted

**Context.** The demo and CI must work without a key, without cost and with the same result each time.

**Decision.** A provider with fixed rules. It gets the same request as a model, reads only the context
in it, and its replies go through the same checks. It is labelled "rules, not AI" everywhere.

**Alternatives.** Replaying recorded model replies looks more impressive, but it breaks with every
change of the context and suggests AI results that are not live. Requiring a key would exclude most
people who want to try the project.

**Consequences.** The whole path can be tested for free. The rules know only a few patterns and fail
visibly on others; this is reported, not tuned away.
