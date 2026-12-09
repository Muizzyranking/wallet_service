# Wallet Service API

A Naira wallet backend built with Django, Django Ninja, PostgreSQL, Redis, and Celery. It supports a single NGN wallet per user, ledger-backed balances, wallet-to-wallet transfers, Paystack deposits, merchant payments, bill payments, subscription tracking with reserved funds, notifications, 2FA, transaction PINs, API keys, staff admin APIs, and reconciliation.

The product name is configurable in one place: `PROJECT_NAME`, `PROJECT_SLUG`, and `PROJECT_DESCRIPTION` in `.env`.

## Features

### Accounts and security
- Email/password registration and login with JWT access/refresh tokens
- Google authorization-code exchange and account linking by verified email
- Email verification and password reset
- Google-only accounts cannot use password login/reset; they receive a “continue with Google” email instead
- TOTP two-factor authentication with recovery codes
- Optional transaction PIN, required for money movement once set
- Device sessions, rate limiting, Argon2 password hashing
- Custom user model with unique email and a 13-digit wallet number

### Wallet and ledger
- One NGN wallet per user
- Integer minor units everywhere (kobo)
- Double-entry ledger with cached wallet balances
- `held` reserves reduce available balance without moving money
- Idempotent deposit webhooks
- Wallet transfers, transaction history, and reconciliation
- Paystack deposits for NGN

### Payments
- Merchant accounts and single-use payment links
- Payment intents confirmed from the payer’s wallet
- Platform fee split between merchant payable and revenue ledger accounts
- Full and partial refunds
- Biller directory and bill payments through a stub provider (immediate success)
- Idempotent payment intent and bill payment requests via `Idempotency-Key`

### Subscriptions
- Subscription tracker for external providers
- Automatic reminders and reserved funds (holds) before renewal
- Manual “mark paid” action; optional debit from the wallet
- No autopay or virtual cards in this MVP

### Payouts
- Bank account resolution and Paystack recipient creation
- Withdrawal scaffold with ledger debit, provider transfer, and reversal on failure
- Gated by `PAYOUTS_ENABLED=False`; set `PAYOUTS_TEST_MODE=True` to exercise the local withdrawal flow without Paystack

### Operations
- In-app notifications and email preferences
- Django admin for all operational models
- Staff-only admin API mounted under `/api/admin`
- Avatar upload with Gravatar fallback
- `health/` endpoint with database check
- Reconciliation management command
- Celery beat jobs for subscription reserves and reminders
- Standard response envelope and global error handlers

## Requirements

- Python 3.13+
- PostgreSQL
- Redis (cache, Celery broker, Celery result backend)
- Paystack account for real NGN deposits
- Google OAuth credentials for Google sign-in

## Setup

### 1. Install dependencies

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv sync --python 3.13
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env`. At minimum set `SECRET_KEY`, `JWT_SECRET_KEY`, database values, `REDIS_URL`, and any provider keys you need. Every supported variable is documented in `.env.example`.

### 3. Database

Apply the committed migrations:

```bash
uv run python manage.py migrate
```

Create an admin user:

```bash
uv run python manage.py createsuperuser
```

### 4. Seed reference data

```bash
uv run python manage.py seed_subscription_providers
uv run python manage.py seed_billers
```

### 5. Static files

Source static files live in `static/`. Collected files go to `staticfiles/`, which WhiteNoise serves in production:

```bash
uv run python manage.py collectstatic --noinput
```

For production, set:

```bash
STATICFILES_STORAGE=whitenoise.storage.CompressedManifestStaticFilesStorage
```

Uploaded media (`MEDIA_ROOT`) is served by Django only when `DEBUG=True`. In production, serve `/media/` through your web server or object storage.

### 6. Run

```bash
uv run python manage.py runserver
```

API docs: `http://localhost:8000/api/docs`

OpenAPI schema: `http://localhost:8000/api/openapi.json`

Health: `http://localhost:8000/health/`

### 7. Celery

```bash
uv run celery -A config worker -l INFO
uv run celery -A config beat -l INFO
```

Beat jobs reserve funds for due subscriptions and send reminders. The database scheduler is used, so `django_celery_beat` migrations must be applied.

## Response envelope

All API endpoints except the Paystack webhook and the plain `health/` endpoint return:

```json
{
  "message": "Human-readable result",
  "data": {},
  "meta": null,
  "errors": null
}
```

Validation errors use the same envelope with `422` and a list of field errors:

```json
{
  "message": "Validation failed",
  "data": null,
  "meta": null,
  "errors": [
    {"field": "email", "message": "value is not a valid email address", "code": "value_error"}
  ]
}
```

Paginated list responses put pagination in `meta`:

```json
{
  "message": "Transactions fetched",
  "data": [],
  "meta": {"page": 1, "page_size": 20, "total": 0, "total_pages": 1, "has_next": false, "has_previous": false},
  "errors": null
}
```

## Authentication

JWT endpoints use `Authorization: Bearer <access>`. Wallet, payment, subscription, notification, payout, and API-key endpoints use JWT. Wallet endpoints also accept `x-api-key: <key>`.

### Auth endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/auth/register` | Register with email/password |
| POST | `/api/auth/login` | Login; returns a 2FA challenge if enabled |
| POST | `/api/auth/refresh` | Rotate refresh token |
| POST | `/api/auth/logout` | Blacklist refresh token |
| POST | `/api/auth/google` | Exchange Google authorization code |
| POST | `/api/auth/2fa/verify` | Complete a 2FA login challenge |
| GET | `/api/auth/me` | Profile and wallet summaries |
| POST | `/api/auth/avatar` | Upload an avatar (multipart field `avatar`) |
| DELETE | `/api/auth/avatar` | Remove the uploaded avatar |
| POST | `/api/auth/email/verify` | Verify email with token |
| POST | `/api/auth/email/resend` | Resend verification email |
| POST | `/api/auth/password/forgot` | Request password reset |
| POST | `/api/auth/password/reset` | Reset password with token |
| POST | `/api/auth/password/change` | Change password while signed in |
| POST | `/api/auth/2fa/setup` | Generate TOTP secret and QR code |
| POST | `/api/auth/2fa/enable` | Enable 2FA and return recovery codes |
| POST | `/api/auth/2fa/disable` | Disable 2FA |
| POST | `/api/auth/pin` | Set or replace transaction PIN |
| GET | `/api/auth/devices` | List active devices |
| DELETE | `/api/auth/devices/{id}` | Revoke a device |

### API keys

API keys have permissions `deposit`, `transfer`, `withdraw`, `pay`, and `read`.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/api-keys/create` | Create a key (shown once) |
| POST | `/api/api-keys/rollover` | Replace an expired key |
| GET | `/api/api-keys/list` | List keys without secrets |
| POST | `/api/api-keys/revoke` | Revoke a key |

## Wallet endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/wallet/` | List the single NGN wallet |
| GET | `/api/wallet/balance` | NGN wallet balance |
| GET | `/api/wallet/transactions` | Paginated transaction history |
| POST | `/api/wallet/deposits` | Initialize an NGN Paystack deposit |
| GET | `/api/wallet/deposits/{reference}` | Deposit status |
| POST | `/api/wallet/transfers` | Transfer to a wallet number |
| GET | `/api/wallet/transfers/{reference}` | Transfer status |
| POST | `/api/wallet/paystack/webhook` | Paystack webhook (signature validated) |

Amounts are always integer minor units. A transfer request:

```json
{
  "wallet_number": "1234567890123",
  "amount": 250000,
  "note": "Lunch",
  "pin": "1234"
}
```

`pin` is required only if the sender has set a transaction PIN. Send `Idempotency-Key` on money-moving requests to make retries safe.

## Payments

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/merchants` | Create a merchant account |
| GET/PATCH | `/api/merchants/me` | Read or update merchant profile |
| POST/GET | `/api/merchants/payment-links` | Create or list payment links |
| GET | `/api/pay/{reference}` | Public payment link details |
| POST | `/api/payments/intents` | Create a payment intent |
| POST | `/api/payments/{reference}/confirm` | Pay from wallet |
| GET | `/api/payments/{reference}` | Payment details |
| GET | `/api/payments` | Paginated payment history |
| POST | `/api/payments/{reference}/refund` | Full or partial refund |
| GET | `/api/bills/providers` | List active billers |
| POST | `/api/bills/pay` | Pay a bill from wallet |
| GET | `/api/bills/payments` | Paginated bill payment history |

Payment confirmation debits the payer wallet and credits the merchant payable ledger account plus platform revenue for the configured fee. Refunds reverse the merchant and fee portions proportionally.

## Subscriptions

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/subscriptions/providers` | List providers |
| GET/POST | `/api/subscriptions` | List or add subscriptions |
| GET | `/api/subscriptions/summary` | Totals, available balance, shortfall |
| GET | `/api/subscriptions/upcoming?days=30` | Upcoming renewals |
| PATCH/DELETE | `/api/subscriptions/{id}` | Update or cancel |
| POST | `/api/subscriptions/{id}/pause` | Pause |
| POST | `/api/subscriptions/{id}/resume` | Resume |
| POST | `/api/subscriptions/{id}/mark-paid` | Record payment; optionally debit wallet |

Subscriptions are a tracker, not autopay. When a renewal is due, a Celery job creates a hold for the amount and sends reminders. `mark-paid` releases the hold for external payments or captures it and debits the wallet when `paid_from_wallet` is true.

## Notifications

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/notifications` | List notifications |
| POST | `/api/notifications/{id}/read` | Mark one as read |
| POST | `/api/notifications/read-all` | Mark all as read |
| GET/PATCH | `/api/notifications/preferences` | Read or update email preferences |

## Payouts

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/payouts/banks` | List banks |
| POST | `/api/payouts/bank-accounts/resolve` | Resolve account name |
| GET/POST | `/api/payouts/bank-accounts` | List or add bank accounts |
| DELETE | `/api/payouts/bank-accounts/{id}` | Remove bank account |
| POST/GET | `/api/payouts/withdrawals` | Create or list withdrawals |
| GET | `/api/payouts/withdrawals/{reference}` | Withdrawal status |

Withdrawals are disabled by default. Keep `PAYOUTS_ENABLED=False` until you are ready to move real money. When disabled, `POST /api/payouts/withdrawals` returns `503`. For local development, `PAYOUTS_TEST_MODE=True` simulates bank lookup, account creation, and successful withdrawals without calling Paystack. Never enable test mode in production.

## Staff admin API

All routes require a JWT for a staff or superuser account.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/admin/overview` | Platform totals and daily counts |
| GET | `/api/admin/users` | Paginated user list with search/filter |
| GET/PATCH | `/api/admin/users/{id}` | User detail or update |
| GET | `/api/admin/transactions` | Paginated transaction list |
| GET | `/api/admin/transactions/{reference}` | Transaction detail |
| GET | `/api/admin/withdrawals` | Paginated withdrawal list |
| GET | `/api/admin/withdrawals/{reference}` | Withdrawal detail |
| GET | `/api/admin/reconciliation` | Wallet cache versus ledger check |

## Email templates

Emails are sent through a provider abstraction. The default `stub` provider records an `EmailLog` and does not make network calls. Replace `APIEmailProvider.send` when you choose a provider.

Templates:

```text
templates/emails/base.html
templates/emails/<type>/body.html
templates/emails/<type>/body.txt
templates/emails/generic/body.html
templates/emails/generic/body.txt
```

Specific templates fall back to `generic` when a type-specific body is missing. The email service passes the template context through.

## Testing

The test suite uses in-memory SQLite, eager Celery tasks and a stub email provider:

```bash
DJANGO_SETTINGS_MODULE=config.test_settings uv run pytest -q
```

Run Django checks:

```bash
uv run python manage.py check
```

Run reconciliation:

```bash
uv run python manage.py reconcile_wallets
```

## Project structure

```text
config/
  settings.py          Django, database, cache, Celery, email, static config
  schema.py            ApiResponse[T], pagination and error schemas
  urls.py              admin, health, /api
  test_settings.py     SQLite test settings

apps/
  accounts/            custom User, profile, devices, 2FA, PIN, auth API
  api_keys/            API key models, permissions, auth backend, API
  core/                APIException, global handlers, pagination, rate limits,
                       idempotency, email service and templates
  wallet/              wallets, double-entry ledger, holds, deposits, transfers
  payments/            merchants, payment links, intents, refunds, bills
  subscriptions/       providers, subscriptions, reserves, reminders
  notifications/       in-app notifications and preferences
  payouts/             bank accounts, withdrawals, Paystack transfers

templates/emails/      HTML and text email templates
static/                source static files
staticfiles/           collected static files (generated; gitignored)
tests/                 API and service tests
```

## Known limitations / deliberate scope

- Email provider is stubbed; set `EMAIL_PROVIDER=api` and implement the provider before relying on delivery.
- The product is NGN-only; USD and multi-wallet behavior are not supported.
- Bill payments use a stub provider and mark payments successful immediately.
- Subscriptions do not autopay and do not issue virtual cards.
- Withdrawals are gated off by default.
- Virtual accounts are deferred.

## Security notes

- Never commit `.env`.
- Use strong unique values for `SECRET_KEY` and `JWT_SECRET_KEY`.
- Set `DEBUG=False`, secure cookies, and HTTPS redirects in production.
- Configure `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and `CORS_ALLOWED_ORIGINS`.
- Paystack webhooks are verified with the Paystack secret key.
- Money movement is atomic and ledger-backed; wallet balances are cached projections of ledger entries.
- Run reconciliation regularly to detect drift.

## License

MIT
