# PaySplit

PaySplit is a salary allocation API for Nigeria. The backend uses FastAPI, SQLAlchemy, PostgreSQL and Alembic.

## Tools and why

- **Language and framework — Python 3.12 and FastAPI.** FastAPI generates the OpenAPI specification and Swagger UI, while Pydantic validates request data. This kept API development and documentation practical for the assessment timebox. Python has weaker compile-time guarantees than Go or TypeScript, so the money paths use type hints, integer kobo amounts and focused split-engine tests.
- **Database — PostgreSQL.** The hosted Render Blueprint provisions Render PostgreSQL; this deployment does not use Supabase. Ledger amounts and fixed allocations are whole kobo stored as `BIGINT`, and percentage rules use integer basis points. The API does not use floating-point arithmetic for money. Database constraints and row locks support consistency. RLS is enabled selectively by migrations; per-user authorization is enforced by the API, and this project does not expose a Supabase Data API.
- **ORM and migrations — SQLAlchemy 2.0 and Alembic.** Models and versioned migrations keep the schema reproducible; the Render container runs `alembic upgrade head` before starting the API.
- **Payments — Monnify sandbox.** Paystack was evaluated, but dedicated virtual-account access in the available setup required a registered business. Monnify's sandbox supports reserved collection accounts and disbursements. All payment operations are restricted to the Monnify sandbox; this is not a live-money flow.
- **KYC — BYTID sandbox.** BYTID provides the hosted Nigerian BVN/NIN, face-match and liveness flow used by the API. Dojah was evaluated but its onboarding required a verified business.
- **Email — Brevo transactional API.** The configured sender has been verified in Brevo. Signup verification and password-reset email paths are implemented; successful delivery from the deployed service has not yet been confirmed end to end.
- **Authentication — Argon2 and JWT.** Passwords are hashed with Argon2. Access JWTs expire after 15 minutes; refresh tokens rotate and only their hashes are stored.
- **Hosting — Render free tier.** Render hosts the API and Blueprint PostgreSQL database. The web service sleeps after 15 minutes without traffic, so the first request after idle can be slow. The free database expires after 30 days; this setup is for an assessment demo, not production.
- **Testing and API documentation — pytest and OpenAPI.** The repository has five split-engine unit tests, a generated `openapi.json`, Swagger UI at `/docs`, and request examples in `API_EXAMPLES.md`. There is no Postman collection, and the tests do not cover provider integrations or deployed end-to-end flows.

## Local setup

1. Copy `.env.example` to `.env` and fill in database/JWT, Monnify, and Brevo settings. `BREVO_SENDER_EMAIL` must be verified in Brevo; set `APP_BASE_URL` to the public API address used in verification links. The payment adapter rejects non-sandbox Monnify hosts.
2. Apply database migrations with `alembic upgrade head`.
3. Run the API with `uvicorn app.main:app --reload`.
4. Open `/docs` for the OpenAPI interface. `/health` is a basic process health check. Request examples are in [API_EXAMPLES.md](API_EXAMPLES.md).

## Implemented API areas

- `/auth`: signup, email verification, verification resend, login, refresh and logout.
- `/users/me/kyc/bytid`: start hosted BYTID sandbox verification and retrieve provider-authoritative KYC status; KYC is updated from a verified Bytid webhook or authenticated status poll.
- `/salary-account`: provision and view a Monnify sandbox reserved account. Provisioning accepts the already verified BVN/NIN for the provider call, compares it against BYTID, rechecks identity and name, and does not persist it.
- `/users`: authenticated profile read/update, including country, phone and expected salary day.
- `/wallets`: Wallet create/read/update/delete, NGN targets and ledger-backed balances/progress. Deletion is soft and blocked for non-zero balances or pending activity.
- `/beneficiaries`: beneficiary setup, account lookup, categories, masked account number responses and linked split-rule lookup.
- `/split-rules`: draft/active rule management for Wallet or Beneficiary destinations.
- `/split-runs`: ledger-backed Run Now and execution history.
- `/transactions`: split allocation history, CSV export, successful-transaction text receipts, and Monnify payout status reconciliation/OTP authorization.
- `/dashboard/summary`: user setup state, ledger balances, expected dates, Wallets and recent splits.
- `/webhooks/monnify`: sandbox collection and payout callback intake, reconciled against Monnify's authoritative transaction status. Confirmed reserved-account credits are ledgered and trigger active rules once per provider transaction reference.

Amounts passed through the API use integer kobo. Wallet targets and balances are NGN.

## Financial execution limits

This is an assessment prototype, not a production-ready payment service. Beneficiary payouts and reserved salary accounts use the Monnify sandbox. Confirmed reserved-account credits are checked against Monnify before they are posted to the salary ledger and automatic split rules run idempotently. Credits to this dedicated account are treated as salary; Monnify does not classify payer intent, so the production salary-only policy still needs a business decision. Run Now and automatic execution require verified KYC. BVN/NIN is only submitted for the account-provisioning request and is not persisted. Automatic calendar scheduling is not implemented: automatic splits run only when a confirmed salary-payment webhook is processed. Wallet-to-salary movement, PDF statements, admin tools, transfer/salary notification emails, and a customer UI remain outstanding. Verification and password-reset emails are implemented, but deployed delivery has not yet been verified end to end.

The app only sends Monnify disbursements and reserves collection accounts when its configured host is exactly `sandbox.monnify.com`. Use sandbox credentials and accounts only. A payout's source account is the configured Monnify sandbox wallet; it is not a live customer-fund flow. Monnify may require an OTP to authorize a payout; the API provides an OTP authorization endpoint. Whether OTP was disabled for this account has not been confirmed. A payout remains pending until the provider confirms its state.

## Deployment

The deployed API is available at [https://paysplit-api-0c52.onrender.com](https://paysplit-api-0c52.onrender.com). Its health endpoint returns `{"status":"ok"}`, and its Swagger UI is at [`/docs`](https://paysplit-api-0c52.onrender.com/docs). `Dockerfile` and `render.yaml` define a free Render web service and PostgreSQL database. The container applies Alembic migrations before starting Uvicorn. Render free services can sleep while idle and the free database expires after 30 days; this is suitable for an assessment demo, not a reliability commitment.

The hosted event flow depends on the Monnify sandbox contract and wallet values being configured in Render and the provider dashboards sending callbacks to the public `/webhooks/monnify` and `/webhooks/bytid` endpoints. Confirm those provider-side webhook settings before the full end-to-end demo. No credentials are committed to this repository.

Do not enable live funds until salary identification, provider event reconciliation, identity data handling, payout controls and the operating model have been reviewed.

## Notes for Reviewers

- **Live API:** https://paysplit-api-0c52.onrender.com/docs
- **Demo video:** Not available yet.
- Payments use the Monnify sandbox and KYC uses the BYTID sandbox. The deployed `/health` endpoint and Swagger UI have been checked. A full signup-to-salary-payment demo has not yet been confirmed.
- Monnify payouts can require OTP. The API supports OTP authorization and payout reconciliation; whether OTP has been disabled for this sandbox account is unconfirmed.
- Known financial execution limits are listed above under **Financial execution limits**.
- **Run locally:** configure `.env`, run `alembic upgrade head`, then run `uvicorn app.main:app`.
