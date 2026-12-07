# Artfary

Order, payment and payout backend for an online art marketplace that sells original
works, limited-edition prints, open prints, gift cards and framing.

Python 3.12, FastAPI, PostgreSQL, Redis. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
for the design and the roadmap.

## Development

```bash
uv sync                 # create .venv with runtime and dev dependencies
uv run pytest           # unit tests (no services needed)
uv run ruff check .
```

Integration tests need PostgreSQL and Redis:

```bash
docker compose up -d db redis
uv run pytest -m integration
```

Run the whole stack (migrations run first, API on http://localhost:58000):

```bash
docker compose up -d api
curl localhost:58000/health
```

## Layout

| Path | Content |
|---|---|
| `src/artfary/money.py` | integer minor-unit money, allocation, cash rounding |
| `src/artfary/domain/` | pure business rules: pricing, tax, shipping, totals, listing rules |
| `src/artfary/db/` | SQLAlchemy models and session handling |
| `src/artfary/services/` | use cases on top of the database |
| `src/artfary/api/` | FastAPI app, routers, schemas, error mapping |
| `migrations/` | Alembic migrations |
| `src/artfary/data/regions.json` | per-region currency, tax and shipping configuration |
| `tests/unit/` | fast tests for the domain rules |
| `tests/integration/` | API tests against real PostgreSQL and Redis |
| `docs/` | architecture notes |
