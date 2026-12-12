# matter-deadlines

Legal matter deadlines, rolled to UK working days, with reminders sent exactly once.

A matter has members and dated deadlines. A deadline on a weekend or a UK bank holiday rolls to the next working day of the matter's jurisdiction. Each member gets reminders before the deadline, through an external messaging provider. A send is safe to retry, and no reminder goes to a person twice.

## Run it

```sh
docker compose up
```

This command needs no keys and no manual steps. It starts Postgres, Redis, the web API, the Celery worker, Celery beat and the fake provider. A one-shot `migrate` service runs the migrations before the app services start. It then fetches the UK bank holidays from GOV.UK, and beat fetches them again every day at 03:00. A migration loads a bundled snapshot first, so the calendar works when GOV.UK is down. The web service is ready when `http://localhost:8000/healthz` returns 200.

Look for a line similar to `migrate-1   | Bank-holiday sync stored 253 holidays.` in the compose logs to show that the initial sync worked.

The secrets in `compose.yaml` are dev-only. The settings refuse them when `DEBUG` is `False`.

The API docs are at `http://localhost:8000/api/docs/`. They work offline. Put a token in "Authorize" as `Token <key>`.

## Track and data source

This is the deadline and reminder engine track. I chose it because its hard part is reliability: a reminder must arrive, and must never arrive twice. Its core logic, the working-day roll and the idempotent send, is also easy to test.

The data source is the GOV.UK bank holidays API, `www.gov.uk/bank-holidays.json`. It is official, free and needs no key. It gives separate calendars for England and Wales, Scotland and Northern Ireland, so each matter can roll by its own jurisdiction.

The messaging provider is a fake service in compose, behind a contract that real email and SMS APIs also offer. Resend, Brevo and Telnyx all accept an `Idempotency-Key` header and send signed status webhooks. A real provider that speaks the contract is a change to `PROVIDER_BASE_URL` and `PROVIDER_API_KEY`.

## My approach, and how I used AI

I used Claude Code for the design and the build, but very much as a tool rather than the pilot. I started a step further back than the system itself, preferring to give myself some context around a fictional company and users to help to make decisions with them in mind. I then moved to the generation of ERD and SAD documents, which in turn led to an API contract artifact. The entire process is very much human in the loop, with the model instructed to stop at any point a decision needs to be made.

After those documents were created, I was able to split the work into "tickets". Although I stopped short of forcing all code to go through a PR process with myself, the commits themselves are split into those tickets to give some idea of how I would split a task like this up. Each ticket was executed by an AI model, with each group of commits reviewed by me before moving onto the next. In this task none of the tickets were executed in parallel, although several could have been.

## Architecture

### Services

All the app services run from one image, with a different command for each.

| Service    | Job                                                                   |
| ---------- | --------------------------------------------------------------------- |
| `db`       | Postgres 17                                                           |
| `redis`    | The Celery broker                                                     |
| `migrate`  | Runs once: migrations, the bank-holiday sync, the demo seed           |
| `web`      | The REST API and the provider webhook                                 |
| `worker`   | All outbound calls: the provider and GOV.UK                           |
| `beat`     | The schedule for the worker                                           |
| `provider` | The fake provider, with random failures, timeouts and signed webhooks |

The web service never calls the provider or GOV.UK while it handles a request.

### Code structure

Each Django app has the same layers, mostly from personal preference over the years to keep models, views and tasks thin of business logic. Business logic lives in one service class per activity, such as `DeadlineService` or `DeliveryService`. Views, Celery tasks and management commands only call one service method, or read through named QuerySet methods such as `visible_to(user)` and `due(now)`. Only service methods write to the database. Services raise `DomainError` subclasses, and one exception handler converts them to RFC 9457 Problem Details. The working-day calendar is a pure class with no Django import.

### Data model

| Model              | What it holds                                                             | Key constraints                                                                                     |
| ------------------ | ------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| `Matter`           | A case, with a reference and a jurisdiction                               | Unique reference                                                                                    |
| `MatterMembership` | A user's role on a matter                                                 | Unique (matter, user)                                                                               |
| `Deadline`         | The nominal date, the rolled date and the skipped days with their reasons | Partial index on open deadlines by date                                                             |
| `Reminder`         | One member, one offset, one send time                                     | One live reminder per (deadline, member, offset). Partial index on scheduled reminders by send time |
| `Delivery`         | One send of one reminder, with a snapshot of the message                  | Unique reminder, unique idempotency key, unique provider message ID                                 |
| `WebhookEvent`     | Each provider callback, for dedupe and audit                              | Unique event ID                                                                                     |
| `BankHoliday`      | One holiday in one division                                               | Unique (division, date)                                                                             |

All primary keys are UUIDs, except `BankHoliday`, which never appears in a URL.

Membership does two jobs. It decides who can see a matter, and who gets its reminders. A user who is not a member gets 404 for that matter and everything under it.

### Background work

Celery beat runs three jobs:

| Job               | When        | What it does                                                                                                                                      |
| ----------------- | ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| Dispatch          | Every 60 s  | Takes up to 100 due reminders at a time with `SELECT … FOR UPDATE SKIP LOCKED`, creates a delivery for each, and queues its send after the commit |
| Sweep             | Every 5 min | Queues again each delivery that has not changed for 10 minutes                                                                                    |
| Bank-holiday sync | 03:00 daily | Upserts the GOV.UK data. A failure or a bad payload keeps the current data                                                                        |

The send task works in two short transactions, with the HTTP call between them, so no row lock is held while the provider answers. A timeout, a connection error, a 5xx or a 429 makes the task retry. The backoff doubles from 2 s, with jitter, up to 60 s, and a `Retry-After` header wins. After 5 attempts the delivery is `failed`. Another 4xx fails it at once.

### How "exactly once" works

- **Two dispatchers at the same time:** `SKIP LOCKED` gives each reminder to one of them. The unique `Delivery.reminder` stops a second delivery.
- **The send task runs twice:** it locks the delivery first. A delivery with a final status makes the second run do nothing.
- **The provider takes the message but times out:** the retry sends the same `Idempotency-Key`, so the provider replays its first answer and sends nothing new. All retries finish inside the provider's key window.
- **The worker dies during a send:** `acks_late` returns the task to the queue, and the sweeper catches what the queue loses.
- **A webhook arrives twice or out of order:** the unique event ID stops the second copy. One transition table moves the status forward only.

Without the provider's help, exactly-once delivery is not possible. After a timeout, we cannot know if the provider sent the message. The idempotency key in the provider contract is what makes the retry safe.

### Trade-offs

- **Roll forward only.** The brief says to roll to the next working day, and that agrees with the civil court rules of England and Wales. One rule applies to all three jurisdictions.
- **One reminder schedule for the firm**: 5, 1 and 0 working days before the deadline, at 09:00 London time. Per-deadline schedules add a model and an API for little gain at this size.
- **A deadline date never changes.** To move a date, cancel the deadline and create a new one. Then the history of sent reminders is never rewritten.
- **A date outside the calendar's years gets a 422.** A guess at a legal deadline is worse than a refusal.
- **Token authentication from DRF.** It is simple and works in Swagger. Its limits are in "Because this is a development build", under "Known limitations".
- **DRF serializers everywhere, no Pydantic.** One validation style, and no new dependency for small, flat payloads.
- **requests, with an explicit timeout on every call,** because requests has no default timeout. Tests fake HTTP with `responses`.
- **No interface for the provider client.** There is one implementation. A second provider with a different contract is the point where an interface earns its place.
- **Nested list endpoints only.** Top-level, filterable lists of deadlines and reminders across all matters are a good next step for a front end. The nested lists cover the scenario.

## Demo users

Compose runs in demo mode. After the migrations, the `migrate` service seeds five users of the fictional firm Harrow & Finch LLP, and the Christmas scenario. A second start adds nothing.

| User     | Role                           | Matters                     |
| -------- | ------------------------------ | --------------------------- |
| `fiona`  | Supervising partner, Edinburgh | Owner of both matters       |
| `priya`  | Associate solicitor, London    | Member of both matters      |
| `tom`    | Paralegal, London              | Member of the London matter |
| `martin` | Risk and compliance manager    | None                        |
| `dev`    | Platform engineer              | None                        |

Every demo user has the password `harrow-finch-demo`. To get a token, send the username and password to the token endpoint:

```sh
curl -s -X POST localhost:8000/api/auth/token/ \
  -H 'Content-Type: application/json' \
  -d '{"username": "priya", "password": "harrow-finch-demo"}'
```

The London matter `HF-2026-0142` has a "File defence" deadline on Fri 1 Jan 2027, which rolls to Mon 4 Jan. The Edinburgh matter `HF-2026-0158` has the same deadline, which rolls to Tue 5 Jan, because 4 Jan is a Scottish holiday. If 1 Jan 2027 is already in the past, the seed creates the matters without a deadline.

Outside demo mode, the seed does nothing and the token endpoint returns 404.

To add bulk rows for the query plans, run `docker compose exec web python manage.py seed_demo --bulk 1000`. Each bulk matter has 5 deadlines and 3 members. The 5-day reminders are marked as sent, with finished deliveries, so the worker does not send them. [`docs/query-plans.md`](docs/query-plans.md) shows the main query plans at 1,000 bulk matters.

## Example requests

[`docs/example-requests.md`](docs/example-requests.md) follows the Christmas scenario step by step, with `curl` and `jq`. It shows the roll, the reminder dates, a send with retries, a provider timeout that sends nothing twice, a cancel and a forged webhook.

## API

| Method and path                                           | Purpose                                                  |
| --------------------------------------------------------- | -------------------------------------------------------- |
| `POST /api/auth/token/`                                   | Get a token for a demo user (demo mode only)             |
| `GET`, `POST /api/matters/`                               | List or create matters                                   |
| `GET`, `PATCH /api/matters/{id}/`                         | Read or update a matter                                  |
| `GET`, `POST /api/matters/{id}/deadlines/`                | List or create a matter's deadlines                      |
| `GET`, `PATCH /api/deadlines/{id}/`                       | Read a deadline, change its title, or cancel it          |
| `GET /api/deadlines/{id}/reminders/`                      | A deadline's reminders, each with its delivery status    |
| `GET /api/calendar/next-working-day/?date=&jurisdiction=` | The roll for any date                                    |
| `POST /webhooks/provider/`                                | Provider status callbacks, signed with Standard Webhooks |
| `GET /healthz`                                            | Database and broker health                               |

Lists use cursor pagination, 50 rows to a page. Every error is `application/problem+json`. A validation error is a 422 with one entry for each field. The matter and reminder lists run a fixed number of queries for any page size, and tests pin the counts.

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

## Test and QA approach

The 106 tests aim at the faults that would do damage in production: a wrong date, a reminder that goes twice, a reminder that never goes, and data that leaks between matters.

- **Integration first.** Tests go through the API client or a service method, on a real Postgres. They do not mock our own code. For example, [`test_a_non_member_gets_404_for_a_matter`](tests/test_matters_api.py#L27) and [`test_christmas_scenario_gives_each_member_reminders_on_23_dec_31_dec_and_4_jan`](tests/test_deadlines_api.py#L38).
- **Concurrency for real.** Two tests run overlapping dispatchers in real threads. [`test_two_overlapping_dispatches_give_one_delivery_per_reminder`](tests/test_deliveries.py#L93) proves one delivery for each reminder. [`test_dispatch_skips_reminders_that_another_dispatcher_holds`](tests/test_deliveries.py#L120) proves that no dispatcher waits for the other.
- **The outside world faked at the HTTP edge.** `responses` fakes the provider and GOV.UK. The tests cover a timeout in [`test_a_timeout_and_its_retry_use_the_same_idempotency_key`](tests/test_deliveries.py#L164), a 429 in [`test_a_429_waits_for_the_retry_after_time`](tests/test_deliveries.py#L196), a GOV.UK 503 in [`test_sync_during_a_gov_uk_outage_changes_nothing`](tests/test_bank_holidays.py#L87), and bad payloads in [`test_sync_with_a_malformed_payload_changes_nothing`](tests/test_bank_holidays.py#L75).
- **The Christmas scenario is the fixture.** The [`christmas_scenario_clock`](tests/conftest.py#L61) fixture sets the test clock to 10 Dec 2026, so the scenario dates stay in the future. The [`christmas_deadline`](tests/conftest.py#L34) fixture is the scenario's deadline.
- **Each test proves one behaviour.** Its name reads as a sentence, and a docstring says what it proves. All the tests are in [`tests/`](tests/).

Claude built each feature test-first, one slice at a time. Beyond the tests:

- I ran the example requests against a fresh clone with `docker compose up`, including the forced provider timeout.
- I captured `EXPLAIN ANALYZE` plans at 1,000 bulk matters, in [`docs/query-plans.md`](docs/query-plans.md).
- I broke the code on purpose to check that a test failed. One webhook test passed with the dedupe removed, so it was rewritten.
- Ruff and basedpyright report no errors, and the OpenAPI schema validates.

### Manual test plan

Start a fresh stack with `docker compose up`. [`docs/example-requests.md`](docs/example-requests.md) has the commands.

| #   | Do this                                                           | Expect this                                                                                                |
| --- | ----------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| 1   | Open `/healthz`                                                   | 200, with the database and the broker `ok`                                                                 |
| 2   | Read the `migrate` log                                            | A "Bank-holiday sync stored … holidays." line and a "Seeded the demo personas" line                        |
| 3   | Get a token with a wrong password                                 | 422 Problem Details                                                                                        |
| 4   | As Tom, list matters                                              | The London matter only                                                                                     |
| 5   | As Tom, read the London deadlines                                 | "File defence", 1 Jan 2027 rolled to 4 Jan, with three skipped days                                        |
| 6   | Ask the calendar for 1 Jan 2027 in Scotland                       | 5 Jan, with "2nd January" skipped                                                                          |
| 7   | As Priya, list the reminders                                      | 9 rows on 23 Dec, 31 Dec and 4 Jan at 09:00 UTC                                                            |
| 8   | As Martin, list the same reminders                                | 404                                                                                                        |
| 9   | As Tom, create a deadline for yesterday                           | 422 "Deadline in the past"                                                                                 |
| 10  | As Tom, create a deadline for today, and wait a minute            | Each due reminder has one `delivered` delivery. Some show 2 attempts                                       |
| 11  | Start the provider with every send timing out, and repeat step 10 | Each delivery shows 2 attempts and `delivered`. The provider log has one "Accepted" line for each reminder |
| 12  | Cancel the deadline from step 10                                  | Sent reminders stay `dispatched`. Unsent ones become `cancelled`                                           |
| 13  | Post a webhook with a wrong signature                             | 401                                                                                                        |
| 14  | Restart the stack with `docker compose up`                        | The seed says that the demo data is already in place                                                       |

With more time, I would test these next:

- A real GOV.UK outage at first start, with the network cut. The tests fake it at the HTTP edge only.
- A worker killed during a send, then the sweeper 10 minutes later.
- The dispatcher with a large backlog and several workers, to see the batches spread.
- A real provider's sandbox, to check its key window against our retry schedule.

## Known limitations

- **One roll rule for three jurisdictions.** Scotland and Northern Ireland have their own court rules. There are no court calendars, half days or office closures.
- **No rules engine.** A user enters the date. The service does not calculate dates such as "14 days after service".
- **Bank-holiday changes do not move open deadlines.** A new or removed holiday changes only deadlines created after the sync. The sync never deletes a holiday that GOV.UK removes.
- **Late reminders go at once.** A deadline created close to its date gets the reminders for days that have passed, at the next dispatch.
- **Members are set only when the matter is created.** There are no endpoints to add or remove a member.
- **No firm-wide audit role.** A risk and compliance user, such as Martin, sees only the matters that list them as a member.
- **No delivery-log endpoint.** The reminders list shows the delivery status. The `Delivery` and `WebhookEvent` tables keep the full record.
- **One channel and one schedule.** Every member gets every reminder, by one email-like channel, at 09:00 London time.
- **The calendar ends where the data ends.** The bundled snapshot covers 2021 to 2029. A later date gets a 422 until GOV.UK publishes it.
- **The fake provider keeps its keys in memory.** A restart of the provider forgets them, and it never retries a failed callback.
- **The client ignores a `Retry-After` given as an HTTP date.** It uses its own backoff instead.
- **No partner escalation.** The owner gets every reminder, not only the day-of reminder.

### Because this is a development build

The service is built to run as one firm's back end, but some parts are for development and the demo only. Before production:

**Authentication.** Set `DEMO_MODE` to `False`, so there are no demo users and no password login. Replace DRF tokens with the firm's single sign-on, or with tokens that expire and are stored hashed. DRF tokens never expire, there is one for each user, and the database holds them in plain text. Add throttling to the API.

**Runtime.** Replace `runserver` with a production application server, behind TLS. Take the secrets from a secret store, not from the compose file. Make Redis persistent, and set the Celery visibility timeout longer than the longest task.

**The provider.** Connect a real provider in its sandbox first. Confirm that its idempotency key window is longer than the full retry schedule, and that its webhooks use a secret that can rotate. The signature check already accepts more than one signature.

**Operations.** Send errors from the web service and the Celery tasks to an error tracker. I recommend Sentry. Today, errors go only to the container logs. Send metrics for each delivery status, and alert on `failed`, on deliveries that the sweeper finds, and on a sync that fails. Give support a delivery-log endpoint to see failures. Add a CI pipeline that runs the tests, ruff and basedpyright.

**Data.** Set a retention period for the message snapshots in `Delivery`, because they hold names and email addresses. Make regular backups of the database, and test a restore.

## Time spent

- Design on 10 Dec 2026: about 1 hour. This covers the architecture document, the API contract, the decision log and the tickets.
- Build and QA on 11 Dec 2026: about 3.5 hours, from the first commit at 13:29 to the last.
- Final review on 12 Dec 2026: about 0.5 hours, mostly a sanity check.
