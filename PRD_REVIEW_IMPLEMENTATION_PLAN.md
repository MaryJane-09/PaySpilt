# PaySplit PRD Review and Implementation Plan

**Source:** PaySplit PRD v1.2 supplied in the project conversation
**Workspace baseline inspected:** FastAPI backend, SQLAlchemy/PostgreSQL models and Alembic migrations, authentication, beneficiary and split-rule routes, split engine/runner, Monnify account lookup integration, and initial ledger tables. This is an early backend foundation, not a complete implementation of the PRD.
**Purpose:** Record material PRD gaps and contradictions, resolve sequencing dependencies, and provide a buildable plan. This is not a legal or provider capability approval.

## Implementation progress (2026-12-10)

The workspace now has an API and sandbox flow covering onboarding through salary allocation:

- Signup, Brevo email verification/resend, login, refresh/logout and password reset. Verification/reset tokens are stored as hashes with expiries and resend cooldowns. A verified sender is configured; email delivery has not yet been exercised end to end.
- User profiles store country, phone and expected monthly salary day. Nigeria users can obtain a BYTID hosted BVN/NIN plus liveness link; KYC updates from an authenticated provider-status poll or signed callback. Approval requires verified ID, matching face and passed liveness.
- NGN Wallet CRUD includes optional targets and ledger balances. Beneficiaries support Monnify account lookup and masked details. Split rules are unique per destination, draft by default, and support fixed/percentage amounts and priority ordering.
- Salary-account provisioning accepts the verified ID once more, matches it to BYTID's masked result, rechecks its identity/name with the BYTID sandbox, forwards it to Monnify sandbox and does not persist or return the raw number.
- Confirmed Monnify reserved-account credit events are checked against Monnify's transaction query before a double-entry salary credit. A unique provider transaction reference prevents duplicate credits and keys the automatic split run. Salary receipts now appear in transaction history/CSV; the dashboard reports account status/details.
- Beneficiary disbursements use Monnify sandbox with a persisted attempt marker, ledger reservation, OTP authorization and provider reconciliation. Uncertain responses remain reserved. Provider host is restricted to `sandbox.monnify.com`.
- OpenAPI (34 paths), API examples, Dockerfile and a Render blueprint are included. BYTID sandbox key and Monnify sandbox authentication have been checked; the latest migration (`9d81c6e4207b`) was applied to the configured database.

The existing suite passes (5 tests, all split-engine tests); it does not yet cover the new provider flows. Full end-to-end account provisioning/payment has not been exercised with a completed BYTID user and Monnify payment simulator. Each confirmed credit to the dedicated account is treated as salary; Monnify does not identify payer intent, so the production salary-only policy remains open. Automatic calendar scheduling, reversal handling for salary credits, PDF statements, admin tooling, event emails and live deployment remain outstanding. This is still a sandbox prototype; do not enable live funds.

## Executive assessment

The PRD is a strong product-scope description, but it is not yet an implementation-ready specification for financial execution. Before live money movement, the team must settle the salary-funds model, provider event and account lifecycle, execution/idempotency unit, transfer state machine, and ledger ownership rules. Requirements also conflict on the relationship between email verification, KYC, configuration, rule activation, and salary receipt.

The current code supports a useful prototype foundation, but several data models are still narrower than the PRD: one generic savings destination instead of multiple Wallets; a reduced KYC status model; split execution keyed by a user-defined cycle key; and ledger accounts without a visible per-entry currency/transaction state model. Provider account lookup exists, but account provisioning, inbound payment confirmation, outbound payout, and reconciliation are not represented in the inspected application routes/services.

## Gaps and contradictions to resolve

### P0 — Resolve before implementing real-money flows

1. **What counts as eligible salary?** The PRD says only salary payments are a funding source, but also acknowledges that other credits could reach the collection account and leaves salary identification open. Specify whether the provider offers reliable salary classification, whether users can label a credit, or whether the v1 account must reject/hold non-salary credits. Do not silently split every inbound credit.
2. **Funds availability and ledger authority.** Define the authoritative event that makes a credit spendable (provider state, settlement state, ledger posting, and any hold). Specify how provider balance, internal ledger balance, pending payouts, reversals, and reconciliation interact. The UI must not infer spendable funds from a notification alone.
3. **Run Now vs automatic execution and pay-cycle identity.** Automatic runs are described per salary payment/pay cycle; Run Now consumes all available unallocated salary. Define whether a manual run consumes a specific incoming payment, combines several payments, or uses a general available balance. Specify idempotency keys for each action and how a later automatic event avoids reusing manually consumed funds.
4. **Destination model and the one-rule constraint.** A destination may be a Wallet or Beneficiary, with one rule per destination. Define stable destination identity, treatment of deleted/disabled destinations, and whether a destination can be edited while a transfer is pending. Do not leave historical execution dependent on mutable destination data.
5. **Allocation math and partial outcomes.** Percentage is based on gross confirmed salary, but the PRD does not state the maximum percentage, whether total percentage rules above 100% are allowed, how percentage rounding remainder is assigned, or how fees affect available funds. “Successful when all applicable allocations succeed” conflicts with skipped rules being “Partially Completed”; define “applicable” precisely and specify the status when no allocation succeeds because every rule is skipped. Define whether failed external payouts release reserved funds immediately or only after reconciliation.
6. **Provider payment lifecycle.** Define payout request, accepted/pending, success, definitive failure, timeout/unknown, reversal/refund, retry and reconciliation transitions. A timeout must not cause a second payout. Identify event authentication, webhook replay handling, polling/reconciliation schedule, and provider reference uniqueness.
7. **KYC and financial permissions.** FR-06 allows configuration before approval and says saved configs do not execute; FR-16 requires explicit activation but says activation can be blocked by incomplete KYC. Decide whether pre-KYC rules can be drafts only, whether users can activate a non-executable rule, and what happens to active rules if approval is revoked. Settle this in one permission matrix enforced by APIs and jobs.
8. **Launch geography.** Executive summary says Nigeria launch, while v1 includes international KYC fields and regional adaptability. Mark international flows as post-launch/configurable unless supported markets, providers, currencies, limits, and operating model are named. Separate launch commitments from architecture extensibility.
9. **Wallet-to-salary movement.** It is Should Have and provider-dependent, but also appears in v1 scope and Definition of Done. Decide whether it is a launch gate or explicitly deferred. Confirm the actual rail, fees, settlement, reversals, and whether it moves within one ledger/provider account or is a payout.
10. **Account model and customer protection.** Confirm legal/operating ownership of collection accounts, safeguarding/segregation, permitted balance-holding duration, account closure, dormant/negative balance behavior, and treatment of unauthorized/returned salary credits. These decisions determine ledger accounts, disclosures, and operational procedures.
11. **Admin salary pay-in.** Define test vs production environment, who can initiate, approval/step-up authentication, amount limits, idempotency, audit evidence, and how test payments are visibly distinguished from customer payroll receipts. “Admin can initiate” is not sufficient control design for a money-moving action.

### P1 — Resolve before feature-complete customer experience

12. **Rule validation and priority.** Priority 1–10 is required, equal priorities tie by earlier-created rule, but the product does not define duplicate priority selection, renumbering, or concurrent updates. Choose whether priorities may tie and define stable ordering across edits.
13. **Expected date semantics.** Day 1–31 with month-end clamping is defined, but timezone, display date around month boundaries, initial unset state, and whether the date is only a display estimate need a single canonical policy. It must never enqueue a split.
14. **Registration/onboarding routing.** FR-01 says users cannot proceed to profile setup before email verification; FR-02 allows dashboard after verification and resume onboarding. Define whether unverified users can sign in and what unverified landing page shows. Clarify if profile setup is a single step or country-specific flow.
15. **Account provisioning lifecycle.** Specify provisioning trigger, idempotency, pending/failed/retry states, provider callbacks, ownership/name requirements, and recovery when the user is verified but provisioning is delayed or rejected.
16. **Currencies and precision.** The launch currency is implied to be NGN, but amount currency is not modeled consistently in the requirements. State whether v1 is NGN-only; specify integer minor units, display formatting, limits, FX prohibition, and percentage rounding rule.
17. **Statements, receipts, and retention.** Define statement period/timezone, CSV/PDF fields, downloadable receipt behavior for pending/failed/reversed activity, retention periods, and access after account closure.
18. **Notifications.** Define required vs optional channels and event timing/content for salary received, each successful disbursement, failures and monthly summaries. Clarify whether salary receipt notices are emitted on confirmed availability or an earlier provider event.
19. **Verification data lifecycle.** Specify which BVN/NIN and biometric artifacts are stored, tokenized or delegated to the provider; masking; access; retention/deletion; re-verification; and provider status mapping. International requirements should be configuration-backed and only shown for supported markets.
20. **Operational ownership and support.** Add reconciliation ownership, provider incident handling, payment exception queues, customer support escalation, dispute/refund handling, and service-level targets for stuck pending transactions.
21. **Success metrics are not instrumentable yet.** Define event names, denominator, reporting window, source of truth, owner, launch threshold, and segmentation for each metric. “Successful split execution” must distinguish run-level and allocation-level outcomes.
22. **Source-document integrity.** The supplied text repeats the full PRD and appears to splice a second copy into FR-14 mid-sentence. Before baselining, remove the duplicate and repair the FR-14 paragraph so requirements can be referenced unambiguously.

## Recommended decisions to unblock engineering

Use these as explicit defaults for product/provider review; they should not be treated as provider or regulatory facts:

- **Launch market:** Nigeria only, NGN only. Keep interfaces extensible, but gate all other jurisdictions until a country/provider configuration is approved.
- **Funding trigger:** only a uniquely identified inbound credit in a provider state explicitly approved as settled/available can fund execution. A generic credit is not presumed to be salary.
- **Execution unit:** every confirmed inbound payment is a distinct funding lot. Automatic processing is idempotent on provider payment reference; Run Now consumes only unallocated, unreserved balance and records the exact funding lots consumed. No pay-cycle key is used as the sole duplicate guard.
- **Balances:** a double-entry ledger is the internal balance source of truth; provider records are reconciled against it. Pending external payouts remain reserved until definitive success/failure/reversal resolution.
- **Rules:** a configured rule is a draft until explicitly activated; activation and execution both require backend eligibility checks. Existing active rules are paused when eligibility is revoked, with a visible reason.
- **Allocation:** percentage rules calculate on original payment gross amount. Fixed rules require full funding or skip. Pending/uncertain amounts count as committed. Define percentage cap and fee treatment before coding; no execution may overdraw available funds.
- **Outcome:** store a run status and independent per-allocation statuses. Derive run outcome from a documented truth table, including all-skipped and all-failed cases.
- **Wallet transfer-back:** keep feature-flagged and out of release acceptance until provider and operating-model support is confirmed.
- **Admin pay-ins:** test environment by default; production use requires separate role, step-up authentication, limits and immutable audit trail.

## Original workspace baseline and implications

This records the state observed before the implementation progress listed above. It is a historical snapshot, not a description of the current routes and models:

- `app/main.py` registers authentication, user, beneficiary, and split-rule routers.
- Existing SQLAlchemy models cover users, beneficiaries, split rules/runs/transfers, refresh tokens, and initial ledger accounts/transactions/entries.
- `app/services/split_engine.py` calculates fixed and percentage allocations in integer minor units; its current tie ordering uses rule ID in the engine, while the runner fetches by priority and creation time.
- `app/services/split_runner.py` creates one generic savings destination and payout reservations; it keys deduplication on `(user_id, cycle_key)` and does not expose the complete PRD lifecycle.
- `app/services/monnify.py` supports beneficiary account-name validation. No inspected route/service implements virtual-account provisioning, inbound salary webhooks, provider payouts, or reconciliation.
- The user model currently has a compact KYC status/tier set; it does not represent email verification, regional onboarding steps, liveness, or the full PRD status vocabulary.
- The current split-rule destination constraint models beneficiary or generic savings, rather than multiple user-owned Wallets and Beneficiaries.

This suggests extending the existing backend incrementally while treating payment execution and ledger invariants as an explicit foundation phase. The plan below is not a claim that listed features are already implemented.

## Implementation plan

### Phase 0 — Product and provider decisions

**Deliverables**

- Decision record for all P0 items above, with product, engineering, compliance and provider owners.
- Nigeria/NGN v1 capability matrix: KYC provider and liveness, virtual account provisioning, inbound event/status model, payout rail, limits/fees, wallet movement support, notification/statement capability.
- State diagrams for verification, account provisioning, inbound salary, split run, allocation/transfer, refund/reversal and admin test pay-in.
- Data classification and retention policy for identity, account and biometric data.

**Exit criteria**

- No unresolved P0 decision affects the first live-money implementation.
- Provider sandbox and event semantics are documented, including idempotency and reconciliation.
- Launch scope explicitly identifies deferred international KYC and Wallet transfer-back if unconfirmed.

### Phase 1 — Domain and security foundation

**Deliverables**

- Normalize user/profile fields: names, country, phone, email verified state, onboarding state and canonical KYC state/history.
- Implement backend authorization policy and resource ownership checks for each user-owned resource.
- Model multiple Wallets, Beneficiaries, destination snapshots, one rule per destination, rule draft/active/paused/deleted states, and audit history.
- Add currency-aware integer minor-unit money types and explicit database constraints/unique indexes.
- Define double-entry ledger posting APIs, transaction and entry constraints, idempotent posting references, and reconciliation identifiers.
- Establish admin identity, roles, session controls and audit event model separately from customer access.

**Exit criteria**

- User data cannot cross user boundaries through API identifiers.
- Every persisted financial amount has currency and minor-unit semantics.
- Ledger posting cannot commit unbalanced entries or reuse a financial reference.
- Destination/rule edits and removals preserve historical snapshots.

### Phase 2 — Registration, verification and account provisioning

**Deliverables**

- Registration, email verification, resend throttling, verified sign-in routing and resumable onboarding.
- Profile country/phone setup and Nigeria BVN-or-NIN path with provider challenge and common liveness integration where required.
- Provider status mapping, user-facing next actions, manual review and re-verification behavior.
- Backend eligibility service used consistently by APIs, jobs, webhooks and admin operations.
- Dedicated collection-account provisioning workflow with idempotent request, status transitions, retry/reconciliation and safe account-detail display.
- Expected salary day setting and month-end-clamped display only.

**Exit criteria**

- Verification status is based on provider-authoritative results.
- Incomplete/rejected/pending users can use only explicitly permitted configuration capabilities.
- Restricted actions fail server-side regardless of client state.
- Provisioning never creates duplicate accounts on retries.
- Expected dates cannot trigger a financial action.

### Phase 3 — Inbound payments, ledger, reconciliation and split engine

**Deliverables**

- Authenticated provider webhook ingestion with signature validation, replay protection, deduplication and event inbox/outbox patterns as appropriate.
- Inbound payment classification, authoritative availability transition, ledger receipt posting, and reconciliation against provider records.
- Funding-lot and allocation reservation model supporting both automatic payment-triggered processing and manual Run Now without double use.
- Deterministic split planning using priority and creation-time ordering, percentage base on original confirmed payment, defined rounding and insufficient-funds rules.
- Persistent split runs and per-rule allocation outcomes; idempotent execution and recovery after crashes/timeouts.
- Accurate run status derivation, including no-success and all-skipped cases.

**Exit criteria**

- Duplicate, delayed and out-of-order provider events cannot create duplicate credits or runs.
- Concurrent Run Now and automatic execution cannot reserve the same funds twice.
- Amounts allocated plus amount remaining plus committed pending amount reconcile to eligible funds.
- A provider timeout never triggers an unverified duplicate transfer.

### Phase 4 — Destinations, payouts and customer financial controls

**Deliverables**

- Wallet CRUD, category, optional target and progress; per-user balances derived from ledger.
- Beneficiary CRUD, bank list/account lookup, revalidation for critical detail changes, masking and immutable transaction history.
- Split-rule create/reconfigure from destination, validation, review/activation, priority management, pause/resume/delete and execution history.
- External transfer state machine, provider payout integration, idempotent instruction key, reservation/release logic, webhook/poll reconciliation and safe retry handling.
- Optional Wallet-to-salary transfer behind a capability flag only after provider approval.

**Exit criteria**

- One rule per destination is enforced at the database and service layers.
- Failed/pending/reversed payouts produce correct ledger effects and never appear as completed prematurely.
- Wallet and salary balances reconcile to the ledger and provider positions.
- KYC, limits, balance and payment authorization are checked server-side at initiation and execution.

### Phase 5 — Customer dashboard, records and notifications

**Deliverables**

- Dashboard with confirmed salary, allocation, wallet balance, remaining funds, expected date and setup prompts clearly separated.
- Split rules vs split executions views; manual Run Now preview and explicit confirmation.
- Searchable/filterable transaction history, transaction details, downloadable supported receipts, CSV/PDF statements.
- Wallet and Beneficiary details with linked rule and activity; target progress is informational.
- Email notifications and preferences with event deduplication and sensitive-data minimization.
- Responsive accessible states for empty, loading, provider outage, pending, partial, failed and reversed outcomes.

**Exit criteria**

- Dashboard, history, receipt and statement totals derive from the same authoritative records.
- Pending and failed movements are visually and semantically distinct from confirmed activity.
- No internal allocation is counted as new income.

### Phase 6 — Admin and operations

**Deliverables**

- Separate admin authentication, password recovery, role-based authorization, step-up controls and audit logs.
- User/search/verification overview, confirmed salary totals, salary payment search, destination/rule/run inspection with masking.
- Test pay-in flow using approved provider environment; eligibility gate for verified users with provisioned accounts; preflight summary; result inspection and immutable traceability.
- Operations views/processes for stuck provisioning, unmatched inbound events, pending payout reconciliation, reversals, failed notifications and ledger/provider mismatches.

**Exit criteria**

- Admins cannot access customer functions without authorization and customer accounts cannot access admin routes.
- Admin test activity has an explicit environment and cannot be mislabeled as live salary.
- Sensitive administrative actions include actor, target, timestamp, reason/reference and outcome in the audit trail.

### Phase 7 — Release readiness

**Deliverables**

- Instrumented success and reliability metrics with source, denominator, reporting window, owner and thresholds.
- Provider sandbox and production readiness review; reconciliation runbook; incident/support escalation process; retention and access review.
- Functional, integration, end-to-end and failure-mode validation for all Must-have requirements.
- Customer disclosures and operating procedures approved for the chosen launch market.

**Exit criteria**

- All P0 decisions are approved and production provider behavior has been verified.
- Zero unresolved duplicate-execution or ledger-balance defects.
- All Must-have paths and failure states satisfy the finalized acceptance criteria.
- Launch metrics and operational ownership are in place.

## Suggested delivery order / first engineering tickets

1. Convert the P0 decisions into a short signed-off decision record; resolve “salary vs any credit” and “Run Now funding lots” first.
2. Produce the payment and split state diagrams plus status truth table.
3. Map each current model/migration to PRD entities; design migrations for wallets, salary accounts, inbound payments, funding lots, allocations, transfer attempts, provider events and audit records.
4. Replace the single generic savings destination with user-owned Wallet entities and an explicit destination abstraction while preserving existing transaction history.
5. Tighten ledger invariants and financial idempotency before wiring provider callbacks or payout retries.
6. Add email verification, profile/onboarding and eligibility policy; migrate KYC status without losing current records.
7. Implement provider account provisioning and inbound payment lifecycle in sandbox, with reconciliation before automatic execution.
8. Implement deterministic run allocation and manual/automatic concurrency controls.
9. Implement payout lifecycle and reconciliation; only then expose active Beneficiary split execution.
10. Complete customer views, receipts/statements, notifications, and admin operations against the stable domain APIs.

## Release slicing recommendation

- **Internal prototype:** user auth, Wallet/Beneficiary configuration, draft rules and a simulated salary event. Clearly label simulation; no real funds.
- **Controlled pilot:** Nigeria-only provider sandbox/approved limited live cohort after ledger, webhook, payout and reconciliation exit criteria pass.
- **General release:** only after operational controls, admin audit, statements/receipts, metrics, support procedures and launch approvals are complete.

Do not describe the existing codebase as satisfying the PRD’s financial controls until the relevant provider-backed and reconciliation paths are implemented and verified.
