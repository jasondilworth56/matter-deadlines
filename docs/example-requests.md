# Example requests

These requests follow the Christmas scenario of the fictional firm Harrow & Finch LLP. They need a new stack from `docker compose up`, `curl` and `jq`. The responses below are shortened. IDs and times will be different on your machine.

The scenario dates are for December 2026. From 1 Jan 2027, the seed creates the matters with no deadline, and steps 3 and 5 find no deadline to show. Step 4 and steps 6 to 9 work on any date.

## 1. Get a token for each persona

Every demo user has the password `harrow-finch-demo`.

```sh
B=localhost:8000
token() {
  curl -s -X POST $B/api/auth/token/ -H 'Content-Type: application/json' \
    -d "{\"username\": \"$1\", \"password\": \"harrow-finch-demo\"}" | jq -r .token
}
TOM=$(token tom)
PRIYA=$(token priya)
MARTIN=$(token martin)
```

A wrong password gets a 422 with the usual error shape:

```sh
curl -s -X POST $B/api/auth/token/ -H 'Content-Type: application/json' \
  -d '{"username": "tom", "password": "wrong"}'
```

```json
{
  "type": "http://localhost:8000/problems/validation-error",
  "title": "Invalid request",
  "status": 422,
  "detail": "One or more fields are invalid.",
  "instance": "/api/auth/token/",
  "errors": [
    {
      "field": "non_field_errors",
      "message": "Unable to log in with provided credentials."
    }
  ]
}
```

## 2. Tom finds the London matter

Tom is a member of the London matter only, so the list shows one matter.

```sh
curl -s $B/api/matters/ -H "Authorization: Token $TOM" | jq '.results[] | {id, reference, title, jurisdiction}'
MATTER=$(curl -s $B/api/matters/ -H "Authorization: Token $TOM" | jq -r '.results[0].id')
```

```json
{
  "id": "12952eb0-…",
  "reference": "HF-2026-0142",
  "title": "Acme Ltd v Northwind plc",
  "jurisdiction": "england-and-wales"
}
```

## 3. The deadline rolls past New Year

On Thu 10 Dec 2026, a court order gives the matter until Fri 1 Jan 2027 to file a defence. The seed entered that deadline through the same service as `POST /api/matters/{id}/deadlines/`. The engine rolls it to Mon 4 Jan, and it gives the reason for each day that it skipped.

```sh
FILE_DEFENCE='.results[] | select(.title == "File defence")'
curl -s $B/api/matters/$MATTER/deadlines/ -H "Authorization: Token $TOM" | jq "$FILE_DEFENCE"
DEADLINE=$(curl -s $B/api/matters/$MATTER/deadlines/ -H "Authorization: Token $TOM" | jq -r "$FILE_DEFENCE | .id")
```

```json
{
  "title": "File defence",
  "nominal_date": "2027-01-01",
  "effective_date": "2027-01-04",
  "skipped": [
    {
      "date": "2027-01-01",
      "reason": "bank_holiday",
      "holiday": "New Year’s Day"
    },
    { "date": "2027-01-02", "reason": "weekend" },
    { "date": "2027-01-03", "reason": "weekend" }
  ],
  "status": "open"
}
```

## 4. The same date in Edinburgh rolls one more day

In Scotland, Mon 4 Jan is the substitute holiday for 2 January. The calendar endpoint shows the roll for any date and jurisdiction.

```sh
curl -s "$B/api/calendar/next-working-day/?date=2027-01-01&jurisdiction=scotland" \
  -H "Authorization: Token $TOM" | jq '{next_working_day, skipped: [.skipped[] | .holiday // .reason]}'
```

```json
{
  "next_working_day": "2027-01-05",
  "skipped": ["New Year’s Day", "weekend", "weekend", "2nd January"]
}
```

The seed also made this matter, `HF-2026-0158`. Fiona and Priya can see it, and Tom cannot.

## 5. Priya checks the reminders

Each of the 3 members gets a reminder 5 working days, 1 working day and 0 working days before the deadline, at 09:00 London time. Counting back skips 25 Dec, 28 Dec (the Boxing Day substitute) and 1 Jan.

```sh
curl -s $B/api/deadlines/$DEADLINE/reminders/ -H "Authorization: Token $PRIYA" \
  | jq -c '.results[] | {recipient, offset_days, send_at, status, delivery}'
```

```json
{"recipient": "68b75f32-…", "offset_days": 5, "send_at": "2026-12-23T09:00:00Z", "status": "scheduled", "delivery": null}
{"recipient": "68b75f32-…", "offset_days": 1, "send_at": "2026-12-31T09:00:00Z", "status": "scheduled", "delivery": null}
{"recipient": "68b75f32-…", "offset_days": 0, "send_at": "2027-01-04T09:00:00Z", "status": "scheduled", "delivery": null}
```

The full response has 9 rows. 09:00 London time is 09:00 UTC in winter.

Martin is not a member of the matter, so the deadline does not exist for him:

```sh
curl -s $B/api/deadlines/$DEADLINE/reminders/ -H "Authorization: Token $MARTIN" | jq -c '{status, detail}'
```

```json
{ "status": 404, "detail": "No Deadline matches the given query." }
```

## 6. A deadline for today sends its reminders now

The scenario's reminders are weeks away. To see a send now, this step uses a known limitation on purpose. "Late reminders go at once" is in the README's [Known limitations](../README.md#known-limitations). Tom adds a deadline for today. Its reminders for 5 days and 1 day before are already late, so the dispatcher sends them at its next run, within a minute. The reminder for today is also sent if it is after 09:00 London time. On a weekend or a bank holiday, the deadline rolls to the next working day, so the reminder for that day stays `scheduled`.

```sh
TODAY_DEADLINE=$(curl -s -X POST $B/api/matters/$MATTER/deadlines/ -H "Authorization: Token $TOM" \
  -H 'Content-Type: application/json' \
  -d "{\"title\": \"Serve witness statements\", \"nominal_date\": \"$(date +%F)\"}" | jq -r .id)
```

After about a minute:

```sh
curl -s $B/api/deadlines/$TODAY_DEADLINE/reminders/ -H "Authorization: Token $PRIYA" \
  | jq -c '.results[] | {offset_days, status, delivery: (.delivery | if . then {status, attempts} else null end)}'
```

```json
{"offset_days": 5, "status": "dispatched", "delivery": {"status": "delivered", "attempts": 1}}
{"offset_days": 1, "status": "dispatched", "delivery": {"status": "delivered", "attempts": 2}}
{"offset_days": 0, "status": "dispatched", "delivery": {"status": "delivered", "attempts": 1}}
```

The fake provider fails 20% of sends with a 503, so some deliveries show 2 attempts. The worker log shows each retry:

```sh
docker compose logs worker | grep retry
```

A date in the past gets a 422:

```sh
curl -s -X POST $B/api/matters/$MATTER/deadlines/ -H "Authorization: Token $TOM" \
  -H 'Content-Type: application/json' -d '{"title": "Late", "nominal_date": "2026-12-01"}' | jq -c '{status, title, detail}'
```

```json
{
  "status": 422,
  "title": "Deadline in the past",
  "detail": "The date 2026-12-01 is before today, 2026-12-11."
}
```

## 7. The provider times out, and the retry sends nothing twice

In the scenario, the provider takes Priya's message on 31 Dec, but it times out before it answers. Start the provider again so that every first send hangs, and the delivery callback comes late:

```sh
PROVIDER_TIMEOUT_RATE=1 PROVIDER_FAILURE_RATE=0 PROVIDER_WEBHOOK_DELAY_SECONDS=15 \
  docker compose up -d --wait provider
```

Then repeat step 6 with a new deadline, and wait about a minute. Each delivery shows 2 attempts and the status `delivered`. The provider log shows one first send (202) and one replay (200) for each reminder, and one "Accepted" line for each reminder:

```sh
docker compose logs provider | grep -c Accepted
docker compose logs provider | grep 'POST /v1/messages' | awk '{print $(NF-1)}' | sort | uniq -c
```

The retry sends the same `Idempotency-Key`, so the provider replays its first answer and does not send again. To return to the usual rates, run `docker compose up -d --wait provider`.

## 8. Tom cancels a deadline

Cancelling cancels the reminders that the service has not sent. Sent reminders stay as they are, with their deliveries.

```sh
curl -s -X PATCH $B/api/deadlines/$TODAY_DEADLINE/ -H "Authorization: Token $TOM" \
  -H 'Content-Type: application/json' -d '{"status": "cancelled"}' | jq -c '{status}'
```

## 9. A forged webhook gets a 401

The webhook endpoint has no token. The Standard Webhooks signature is its authentication.

```sh
curl -s -X POST $B/webhooks/provider/ -H 'Content-Type: application/json' \
  -H 'webhook-id: msg_forged' -H "webhook-timestamp: $(date +%s)" \
  -H 'webhook-signature: v1,AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=' \
  -d '{"type": "message.delivered", "data": {}}' | jq -c '{status, title}'
```

```json
{ "status": 401, "title": "Invalid webhook signature" }
```
