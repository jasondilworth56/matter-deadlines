# matter-deadlines

Legal matter deadlines, rolled to UK working days, with reminders sent exactly once.

## Run it

```sh
docker compose up
```

This command needs no keys and no manual steps. It starts Postgres, Redis, the web API, the Celery worker, Celery beat and the fake provider. A one-shot `migrate` service runs the migrations before the app services start. It then fetches the UK bank holidays from GOV.UK, and beat fetches them again every day at 03:00. A migration loads a bundled snapshot first, so the calendar works when GOV.UK is down. The web service is ready when `http://localhost:8000/healthz` returns 200.

The secrets in `compose.yaml` are dev-only. The settings refuse them when `DEBUG` is `False`.

The API docs are at `http://localhost:8000/api/docs/`. They work offline. Put a token in "Authorize" as `Token <key>`.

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
