# Artfary architecture

Artfary is the order, payment and payout backend of an online art marketplace.
Artists list three kinds of work, and the marketplace also sells two add-ons:

| Kind | Stock model | Notes |
|---|---|---|
| `ORIGINAL` | exactly one unit | ships in a crate; reduced VAT in some EU regions |
| `EDITION` | limited run of N numbered prints | each sold print is assigned an edition number |
| `OPEN_PRINT` | unlimited, printed on demand | ships in a tube |
| `GIFT_CARD` | unlimited | tax-exempt at sale, never discounted by coupons |
| `FRAMING` | service add-on to a print | taxed as a standard-rate good |

## Layers

```
api/          FastAPI routers, request/response schemas, error mapping, middleware
services/     use cases: checkout, payments, refunds, inventory, payouts, reconciliation
domain/       pure rules with no I/O: money, pricing, tax, shipping, totals, order state
db/           SQLAlchemy models, session and unit of work, repositories
cache/        Redis-backed caches (listing availability, order totals, idempotency)
payments/     payment service provider (PSP) client, webhook verification and dispatch
jobs/         Postgres-backed job queue, worker loop, scheduled jobs
cli.py        operator CLI (reconciliation, payouts, inspection)
```

Rules that decide money live in `domain/` and are pure functions over integers of
minor currency units. Services load state, call the domain, and persist the result
inside one database transaction. Side effects that must not happen unless the
transaction commits (cache invalidation, outbound webhooks, emails) go through the
transactional outbox and run after commit.

## Money

* `Money.amount` is an `int` of minor units: cents for USD/EUR/GBP/CHF, yen for JPY.
* Floating point is never used for money. Decimal is used only for rates, and every
  Decimal → int conversion names its rounding mode.
* Proportional splits (coupon allocation, shipping allocation, refunds) use the
  largest-remainder method, so parts always sum exactly to the whole.

## Pricing pipeline

`domain.totals.compute_cart_totals` is the single source of truth for what a cart
costs. Order creation stores its output as an immutable snapshot on the order.

1. **Line subtotal**: `unit_price × qty`.
2. **Line discount** (artist promotion): percent of the line subtotal, or a fixed
   amount per unit; never more than the line subtotal.
3. **Coupon**: computed on the *post-line-discount* subtotal of eligible lines (gift
   cards are never eligible), capped by the coupon's maximum, then allocated across the
   eligible lines in proportion to their post-line-discount amounts.
4. **Shipping**: per region and shipping class; tubes and flat mail are free above the
   region's threshold, crates never are.
5. **Tax**: per region (see below), on the net line amounts and, depending on the
   region, on shipping.
6. **Cash rounding**: regions with a cash increment (CHF: 0.05) round the grand total.

## Tax model

Each region in `src/artfary/data/regions.json` defines:

| Field | Meaning |
|---|---|
| `basis` | `EXCLUSIVE` (US sales tax: tax added on top) or `INCLUSIVE` (VAT: prices include tax) |
| `rates` | percent per tax category; `ART_ORIGINAL` falls back to `STANDARD`; `EXEMPT` is always 0 |
| `rounding` | `HALF_UP`, `HALF_EVEN` or `DOWN` (Japan truncates consumption tax) |
| `level` | `LINE`: round each line's tax, then sum. `INVOICE`: sum unrounded tax per rate, round once per rate |
| `shipping_tax` | `NONE`, `STANDARD` (shipping taxed at the standard rate) or `PROPORTIONAL` (shipping split across the goods by value; each share is taxed at its goods' rate, so exempt goods carry untaxed shipping) |
| `cash_increment` | smallest payable unit of the grand total, in minor units |

`INVOICE` rounding and `PROPORTIONAL` shipping are where mixed carts (standard,
reduced and exempt goods together) differ from single-category carts. Tests in
`tests/unit/test_tax.py` pin down the expected cent-level results for each region.

## API conventions

* Admin endpoints require `X-Api-Key`. Errors share one shape:
  `{"error": {"code": "...", "message": "..."}}`.
* Listings carry a `version`. `GET` returns it as `ETag`; `PATCH` requires
  `If-Match: "<version>"` and answers `412` if another write got there first and
  `428` if the header is missing.
* List endpoints use keyset pagination on `(created_at, id)` with an opaque cursor.

## Order lifecycle

```
PENDING_PAYMENT ──pay──▶ PAID ──fulfil──▶ FULFILLING ──ship──▶ SHIPPED ──▶ DELIVERED
      │                   │
      └──expire/cancel──▶ CANCELLED     PAID/FULFILLING/SHIPPED/DELIVERED ──refund──▶ (PARTIALLY_)REFUNDED
```

Checkout reserves stock with a time-limited hold. Payment success converts the hold
into a sale (and allocates an edition number for `EDITION` items); expiry releases it.

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| 0 | Project scaffold, lint/type/test CI | done |
| 1 | Domain core: money, pricing, tax, shipping, totals | done |
| 2 | Persistence: models, migrations, catalog/artist/coupon/customer API, Docker Compose | done |
| 3 | Carts and checkout: stock holds, order snapshots, idempotency keys, totals cache | planned |
| 4 | Payments: PSP client, webhooks, order state machine, edition numbering | planned |
| 5 | Ledger (double entry) and refunds | planned |
| 6 | Job queue, outbox, hold sweeper, artist payouts, settlement reconciliation, CLI | planned |
| 7 | Observability, rate limiting, end-to-end tests | planned |
