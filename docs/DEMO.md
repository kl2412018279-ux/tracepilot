# Demo walkthrough

About five minutes. Start with `cp .env.example .env && make up` and open <http://localhost:3000>.

1. **Cause a failure.** Continue as Dana. Trigger "Shipment bookings fail with 504". This slows down
   a mock payment gateway and sends five real bookings through FreightFlow.
2. **Investigate.** Start an investigation. The result cites log lines, a trace and
   `freightflow/payments.py`. Click a reference such as E10 to see the evidence, and compare each
   quote with the inference drawn from it.
3. **Propose a patch.** The panel "What has happened" shows that the patch is generated and nothing
   else. In review-only mode there is no button to run it.
4. **Ask for approval.** Dana cannot approve. Sign out, continue as Riley, open Approvals and
   approve. Because the patch was never executed, this must be acknowledged first.
5. **Watch it abstain.** Trigger "Customer reports slow booking" and investigate. Nothing is wrong in
   that window, so no cause is given.
6. **Measure.** Run `make eval` and open Evaluations. Open the failed case `misleading-code-defect`
   to see how the rules went wrong.

With `make up-validation` (read [SECURITY.md](SECURITY.md) first), step 3 offers "Run tests in
sandbox": the new test fails without the fix, passes with it, and the suite passes.

Say it when you present this: the default provider follows fixed rules, and FreightFlow's defects
were planted.
