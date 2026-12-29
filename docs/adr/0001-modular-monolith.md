# 0001: Modular monolith

**Status:** accepted

**Context.** Incidents, investigations, patches and evaluations share transactions and data. One
person maintains the project.

**Decision.** One Python package, run as an API process and as worker processes, with one database.
Module boundaries are enforced by review, not by a network.

**Alternatives.** Services per domain would add deployment, versioning and distributed transactions
without a scaling need. Running investigations inside the API process would lose work on restart.

**Consequences.** Simple to run and test. Workers scale by adding processes. The modules can be
imported wrongly, and nothing but review prevents it.
