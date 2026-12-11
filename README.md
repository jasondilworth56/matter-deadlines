# matter-deadlines

Legal matter deadlines, rolled to UK working days, with reminders sent exactly once.

## Run it

```sh
docker compose up
```

This command needs no keys and no manual steps. It starts Postgres, Redis, the web API, the Celery worker, Celery beat and the fake provider. A one-shot `migrate` service runs the migrations before the app services start. It then fetches the UK bank holidays from GOV.UK, and beat fetches them again every day at 03:00. A migration loads a bundled snapshot first, so the calendar works when GOV.UK is down. The web service is ready when `http://localhost:8000/healthz` returns 200.

The secrets in `compose.yaml` are dev-only. The settings refuse them when `DEBUG` is `False`.

The API docs are at `http://localhost:8000/api/docs/`. They work offline. Put a token in "Authorize" as `Token <key>`.

## Demo users

Compose runs in demo mode. After the migrations, the `migrate` service seeds five users of the fictional firm Harrow & Finch LLP, and the Christmas scenario. A second start adds nothing.

| User | Role | Matters |
|---|---|---|
| `fiona` | Supervising partner, Edinburgh | Owner of both matters |
| `priya` | Associate solicitor, London | Member of both matters |
| `tom` | Paralegal, London | Member of the London matter |
| `martin` | Risk and compliance manager | None |
| `dev` | Platform engineer | None |

Every demo user has the password `harrow-finch-demo`. To get a token, send the username and password to the token endpoint:

```sh
curl -s -X POST localhost:8000/api/auth/token/ \
  -H 'Content-Type: application/json' \
  -d '{"username": "priya", "password": "harrow-finch-demo"}'
```

The London matter `HF-2026-0142` has a "File defence" deadline on Fri 1 Jan 2027, which rolls to Mon 4 Jan. The Edinburgh matter `HF-2026-0158` has the same deadline, which rolls to Tue 5 Jan, because 4 Jan is a Scottish holiday. If 1 Jan 2027 is already in the past, the seed creates the matters without a deadline.

Outside demo mode, the seed does nothing and the token endpoint returns 404.

To add bulk rows for the query plans, run `docker compose exec web python manage.py seed_demo --bulk 1000`. Each bulk matter has 5 deadlines and 3 members. The 5-day reminders are marked as sent, with finished deliveries, so the worker does not send them. [`docs/query-plans.md`](docs/query-plans.md) shows the main query plans at 1,000 bulk matters.

## Run the tests

```sh
docker compose run --rm web pytest
```

Compose builds the image again before each run, so the tests use the current code.

## Run the tests on the host

The tests use the Postgres and Redis from compose, through ports 55433 and 56379.

```sh
docker compose up -d db redis
cp .env.example .env
export UV_ENV_FILE=.env
uv run pytest
uv run ruff check
uv run ruff format --check
```

basedpyright is configured in `pyproject.toml` for the editor. Run `uv run basedpyright` to check the types by hand. No step enforces it.
