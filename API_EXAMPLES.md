# PaySplit API quick reference

Interactive OpenAPI: `/docs` (also `/redoc`). Amounts are integer kobo. All routes below use JSON unless stated otherwise. Authenticated routes require `Authorization: Bearer <access_token>`.

## Authentication

```http
POST /auth/signup
Content-Type: application/json

{"email":"user@example.com","password":"Use-a-long-unique-password","first_name":"Ada","last_name":"Okafor"}
```

Verify the email link delivered by Brevo, then:

```http
POST /auth/login
Content-Type: application/json

{"email":"user@example.com","password":"Use-a-long-unique-password"}
```

Use `/auth/refresh`, `/auth/logout`, `/auth/password-reset` and `/auth/password-reset/confirm` for session and recovery flows. Signup requires a configured verified Brevo sender.

## Nigerian identity verification (Bytid sandbox)

```http
POST /users/me/kyc/bytid
Authorization: Bearer <access_token>
```

The response contains `verification_url`. Send the user to that hosted Bytid page to choose BVN/NIN and complete liveness. The backend does not receive or store their raw identifier. Poll `GET /users/me/kyc/bytid` for the provider-authoritative result. For signed callbacks, configure `/webhooks/bytid` in the Bytid sandbox dashboard and set `BYTID_WEBHOOK_SECRET` to that endpoint's signing secret. Only a completed verification with verified ID, matched face, and passed liveness unlocks KYC-gated actions.

After BYTID reports the user verified, provision their Monnify sandbox salary account:

```http
POST /salary-account/provision
Authorization: Bearer <access_token>
Content-Type: application/json

{"id_type":"bvn","id_number":"<the same verified 11-digit BVN>"}
```

Use `nin` if that was the verified ID type. The backend compares it with BYTID's masked result, rechecks the identifier and the user's name through BYTID, then forwards it to Monnify for reserved-account creation. It is not persisted or returned. View provisioning status and account details with `GET /salary-account` or `/dashboard/summary`.

## Configure destinations and rules

```http
POST /wallets
Authorization: Bearer <access_token>
Content-Type: application/json

{"name":"Emergency fund","category":"emergency","target_kobo":50000000}
```

```http
POST /beneficiaries
Authorization: Bearer <access_token>
Content-Type: application/json

{"label":"Mum","category":"family","bank_code":"<sandbox bank code>","account_number":"<sandbox account number>"}
```

```http
POST /split-rules
Authorization: Bearer <access_token>
Content-Type: application/json

{"name":"Emergency savings","destination_type":"wallet","wallet_id":"<wallet UUID>","rule_type":"percentage","basis_points":1000,"priority":1,"is_active":false}
```

Create rules as drafts, inspect them, and activate only after the user's provider verification has been approved. A destination supports one non-deleted rule. Wallet deletion is soft and is rejected while its balance is non-zero or activity is pending; its history remains available.

## Run and inspect

```http
POST /split-runs/run-now
Authorization: Bearer <access_token>
Content-Type: application/json

{"idempotency_key":"<new UUID>"}
```

Read `/split-runs`, `/split-runs/{run_id}`, `/transactions`, `/transactions/{reference}`, and `/dashboard/summary`. CSV export is `/transactions/statement.csv?start_at=2026-01-01T00:00:00Z&end_at=2027-01-01T00:00:00Z`. Successful transfers have a text receipt at `/transactions/{reference}/receipt`. A pending Monnify transfer can be checked at `/transactions/{reference}/reconcile`; if Monnify requires OTP, submit it to `/transactions/{reference}/authorize`.

## Provider callbacks

Configure Monnify sandbox Transaction Completion callbacks to `POST /webhooks/monnify`. Successful reserved-account payments are verified server-to-server with Monnify before one ledger credit and automatic split run are created. Other collection events are ignored. The endpoint is restricted to the Monnify sandbox host.

## Current financial boundary

Confirmed payments to the dedicated reserved account are treated as salary in this sandbox prototype. The backend cannot independently determine payer intent from a bank transfer, so the production salary-only policy still needs a decision. Do not seed collection balances directly. Automatic calendar scheduling, PDF statements and admin tools remain outstanding. See README for the implementation boundary and deployment setup.
