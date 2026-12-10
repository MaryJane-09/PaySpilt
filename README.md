# PaySplit

PaySplit is a salary allocation API for Nigeria. The backend uses FastAPI, SQLAlchemy, PostgreSQL and Alembic.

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

This is an assessment prototype, not a production-ready payment service. Beneficiary payouts and reserved salary accounts use the Monnify sandbox. Confirmed reserved-account credits are checked against Monnify before they are posted to the salary ledger and automatic split rules run idempotently. Credits to this dedicated account are treated as salary; Monnify does not classify payer intent, so the production salary-only policy still needs a business decision. Run Now and automatic execution require verified KYC. BVN/NIN is only submitted for the account-provisioning request and is not persisted. Automatic calendar scheduling, Wallet-to-salary movement, PDF statements, admin tools, transfer notification emails, and a customer UI remain outstanding.

The app only sends Monnify disbursements and reserves collection accounts when its configured host is exactly `sandbox.monnify.com`. Use sandbox credentials and accounts only. A payout's source account is the configured Monnify sandbox wallet; it is not a live customer-fund flow.

## Deployment

`Dockerfile` and `render.yaml` provide a free Render blueprint for the API and a free PostgreSQL instance. Create the service from the repository, then set the unsynced sandbox and Brevo variables in Render. Set `APP_BASE_URL` to the deployed API URL. The container applies Alembic migrations before starting Uvicorn. Render free services can sleep while idle and the free database is time-limited; this is suitable for an assessment demo, not a reliability commitment.

Required assessment work still needs provider-owned setup: Monnify sandbox contract/wallet and a public webhook URL configured in the Monnify dashboard. No credentials are committed to this repository.

Do not enable live funds until salary identification, provider event reconciliation, identity data handling, payout controls and the operating model have been reviewed.
