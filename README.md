# matter-deadlines

Legal matter deadlines, rolled to UK working days, with reminders sent exactly once.

## Run it locally

1. Start Postgres:

   ```sh
   docker run -d --name matter-deadlines-db -p 127.0.0.1:55433:5432 \
     -e POSTGRES_DB=matter_deadlines -e POSTGRES_USER=matter_deadlines \
     -e POSTGRES_PASSWORD=matter_deadlines postgres:17-alpine
   ```

2. Copy the dev settings, and tell uv to read them:

   ```sh
   cp .env.example .env
   export UV_ENV_FILE=.env
   ```

3. Migrate and start the server:

   ```sh
   uv run manage.py migrate
   uv run manage.py runserver
   ```

## Checks

```sh
uv run pytest
uv run ruff check
uv run ruff format --check
```
