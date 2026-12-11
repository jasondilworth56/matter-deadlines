# Query plans

These plans show the two queries that run most often against the largest table. They come from `EXPLAIN (ANALYZE, BUFFERS)` on PostgreSQL 17.11, in the compose stack, on 11 Dec 2026.

## No N+1 queries

No list in the API runs a query for each row:

- The matter list runs 2 queries for any page size: the matters, then one `prefetch_related` for all their members. [`test_matter_list_runs_a_fixed_number_of_queries`](../tests/test_matters_api.py#L41) pins the count.
- The reminders list runs 2 queries for any number of reminders: the deadline, then the page with each delivery joined in. [`test_the_reminders_list_runs_a_fixed_number_of_queries_as_reminders_increase`](../tests/test_reminders_api.py#L64) pins the count with 3 rows and with 15.
- The deadline list reads only the deadline's own columns. `skipped` is a JSON column on the deadline, and `matter` is the foreign key's ID.
- The dispatcher reads each batch of 100 reminders, with their deadline, matter and recipient, in one query. The plans below show it.

The dispatcher writes one delivery and updates one reminder for each row in the batch. These writes are on purpose: each reminder gets its own delivery with its own idempotency key.

## The data

The demo seed and `seed_demo --bulk 1000` made these rows. `ANALYZE` ran before the plans.

| Table | Rows |
|---|---|
| Deadlines | 5,001 |
| Reminders | 45,006, of which 24,006 are scheduled |
| Deliveries | 12,000 |

Each bulk matter has 3 members and 5 deadlines over the next two years. One deadline in each matter is cancelled. The 5-day reminders have finished deliveries.

## To make the plans again

Run these lines in `docker compose exec web python manage.py shell`. The dispatcher query locks rows, so it must run in a transaction.

```python
import datetime
from django.db import transaction
from django.utils import timezone
from deadlines.models import Deadline, Reminder

later = timezone.now() + datetime.timedelta(days=365)
with transaction.atomic():
    print(
        Reminder.objects.due(later)
        .select_related("deadline__matter", "recipient")
        .select_for_update(skip_locked=True, of=("self",))[:100]
        .explain(analyze=True, buffers=True)
    )

deadline = Deadline.objects.filter(status="open").last()
print(
    Reminder.objects.for_deadline(deadline)
    .with_delivery()
    .order_by("send_at")[:51]
    .explain(analyze=True, buffers=True)
)
```

## The dispatcher

`DeliveryService.dispatch_due_reminders` runs every 60 seconds. It takes up to 100 due reminders, locks them, and skips rows that another worker has locked.

```sql
SELECT … FROM deadlines_reminder
  INNER JOIN deadlines_deadline ON …
  INNER JOIN matters_matter ON …
  INNER JOIN accounts_user ON …
WHERE send_at <= %s AND status = 'scheduled'
ORDER BY send_at ASC
LIMIT 100
FOR UPDATE OF deadlines_reminder SKIP LOCKED
```

### Nothing due

This is the usual case: most runs find nothing to send. The partial index `reminder_scheduled_send_at` holds only scheduled reminders, so the query reads 2 index pages and stops.

```text
Limit  (cost=0.84..30.95 rows=2 width=403) (actual time=0.007..0.007 rows=0 loops=1)
  Buffers: shared hit=2
  ->  LockRows  (cost=0.84..30.95 rows=2 width=403) (actual time=0.006..0.007 rows=0 loops=1)
        Buffers: shared hit=2
        ->  Nested Loop  (cost=0.84..30.93 rows=2 width=403) (actual time=0.006..0.007 rows=0 loops=1)
              Join Filter: (accounts_user.id = deadlines_reminder.recipient_id)
              Buffers: shared hit=2
              ->  Nested Loop  (cost=0.84..29.55 rows=2 width=263) (actual time=0.006..0.006 rows=0 loops=1)
                    Buffers: shared hit=2
                    ->  Nested Loop  (cost=0.57..28.93 rows=2 width=187) (actual time=0.006..0.006 rows=0 loops=1)
                          Buffers: shared hit=2
                          ->  Index Scan using reminder_scheduled_send_at on deadlines_reminder  (cost=0.29..12.33 rows=2 width=74) (actual time=0.006..0.006 rows=0 loops=1)
                                Index Cond: (send_at <= '2026-12-11 16:36:51.895108+00'::timestamp with time zone)
                                Filter: ((status)::text = 'scheduled'::text)
                                Buffers: shared hit=2
                          ->  Index Scan using deadlines_deadline_pkey on deadlines_deadline  (cost=0.28..8.30 rows=1 width=113) (never executed)
                                Index Cond: (id = deadlines_reminder.deadline_id)
                    ->  Index Scan using matters_matter_pkey on matters_matter  (cost=0.28..0.31 rows=1 width=76) (never executed)
                          Index Cond: (id = deadlines_deadline.matter_id)
              ->  Materialize  (cost=0.00..1.14 rows=9 width=140) (never executed)
                    ->  Seq Scan on accounts_user  (cost=0.00..1.09 rows=9 width=140) (never executed)
Planning:
  Buffers: shared hit=236
Planning Time: 0.737 ms
Execution Time: 0.057 ms
```

### A backlog of 11,904 due reminders

To show a backlog, `now` is one year later. The query reads the partial index in send order and stops after 100 rows. It does not read the other 11,804 due rows, and it does not sort. The joins use the primary keys, and Memoize stops repeat lookups for the same deadline, matter or user.

```text
Limit  (cost=1.01..55.35 rows=100 width=403) (actual time=0.104..0.315 rows=100 loops=1)
  Buffers: shared hit=428
  ->  LockRows  (cost=1.01..6503.39 rows=11967 width=403) (actual time=0.103..0.309 rows=100 loops=1)
        Buffers: shared hit=428
        ->  Nested Loop  (cost=1.01..6383.72 rows=11967 width=403) (actual time=0.100..0.281 rows=100 loops=1)
              Buffers: shared hit=328
              ->  Nested Loop  (cost=0.86..6099.60 rows=11967 width=263) (actual time=0.093..0.245 rows=100 loops=1)
                    Buffers: shared hit=318
                    ->  Nested Loop  (cost=0.58..5490.76 rows=11967 width=187) (actual time=0.071..0.172 rows=100 loops=1)
                          Buffers: shared hit=228
                          ->  Index Scan using reminder_scheduled_send_at on deadlines_reminder  (cost=0.29..3591.29 rows=11967 width=74) (actual time=0.014..0.047 rows=100 loops=1)
                                Index Cond: (send_at <= '2027-12-11 16:36:51.895115+00'::timestamp with time zone)
                                Filter: ((status)::text = 'scheduled'::text)
                                Buffers: shared hit=138
                          ->  Memoize  (cost=0.29..0.35 rows=1 width=113) (actual time=0.001..0.001 rows=1 loops=100)
                                Cache Key: deadlines_reminder.deadline_id
                                Cache Mode: logical
                                Hits: 70  Misses: 30  Evictions: 0  Overflows: 0  Memory Usage: 10kB
                                Buffers: shared hit=90
                                ->  Index Scan using deadlines_deadline_pkey on deadlines_deadline  (cost=0.28..0.34 rows=1 width=113) (actual time=0.001..0.001 rows=1 loops=30)
                                      Index Cond: (id = deadlines_reminder.deadline_id)
                                      Buffers: shared hit=90
                    ->  Memoize  (cost=0.29..0.32 rows=1 width=76) (actual time=0.001..0.001 rows=1 loops=100)
                          Cache Key: deadlines_deadline.matter_id
                          Cache Mode: logical
                          Hits: 70  Misses: 30  Evictions: 0  Overflows: 0  Memory Usage: 6kB
                          Buffers: shared hit=90
                          ->  Index Scan using matters_matter_pkey on matters_matter  (cost=0.28..0.31 rows=1 width=76) (actual time=0.001..0.001 rows=1 loops=30)
                                Index Cond: (id = deadlines_deadline.matter_id)
                                Buffers: shared hit=90
              ->  Memoize  (cost=0.15..0.16 rows=1 width=140) (actual time=0.000..0.000 rows=1 loops=100)
                    Cache Key: deadlines_reminder.recipient_id
                    Cache Mode: logical
                    Hits: 95  Misses: 5  Evictions: 0  Overflows: 0  Memory Usage: 2kB
                    Buffers: shared hit=10
                    ->  Index Scan using accounts_user_pkey on accounts_user  (cost=0.14..0.15 rows=1 width=140) (actual time=0.001..0.001 rows=1 loops=5)
                          Index Cond: (id = deadlines_reminder.recipient_id)
                          Buffers: shared hit=10
Planning:
  Buffers: shared hit=28
Planning Time: 0.398 ms
Execution Time: 0.435 ms
```

The `Filter` line repeats the index's own condition. Each row passes it, so it costs nothing.

`Limit` sits above `LockRows` in the plan, so Postgres stops locking rows when it has 100. The joined rows are not locked, because the query locks only `deadlines_reminder`.

## The reminders list

`GET /api/deadlines/{id}/reminders/` runs two queries. The deadline in these plans has 9 reminders: 3 members, each with 3 offsets.

### The deadline lookup

The first query finds the deadline, and checks that the user is a member of its matter. It uses the deadline's primary key and the unique index on membership `(matter, user)`.

```text
Limit  (cost=0.84..17.01 rows=1 width=107) (actual time=0.023..0.024 rows=1 loops=1)
  Buffers: shared hit=9
  ->  Nested Loop  (cost=0.84..17.01 rows=1 width=107) (actual time=0.023..0.024 rows=1 loops=1)
        Join Filter: (matters_matter.id = deadlines_deadline.matter_id)
        Buffers: shared hit=9
        ->  Nested Loop  (cost=0.56..16.62 rows=1 width=123) (actual time=0.014..0.014 rows=1 loops=1)
              Buffers: shared hit=6
              ->  Index Scan using deadlines_deadline_pkey on deadlines_deadline  (cost=0.28..8.30 rows=1 width=107) (actual time=0.005..0.005 rows=1 loops=1)
                    Index Cond: (id = '0c893dbc-c77a-4671-a6e0-b0bbf446e9b0'::uuid)
                    Buffers: shared hit=3
              ->  Index Only Scan using matter_membership_matter_user on matters_mattermembership  (cost=0.28..8.30 rows=1 width=16) (actual time=0.007..0.008 rows=1 loops=1)
                    Index Cond: ((matter_id = deadlines_deadline.matter_id) AND (user_id = '849fa4d2-904a-4b26-b435-4deb97393e19'::uuid))
                    Heap Fetches: 1
                    Buffers: shared hit=3
        ->  Index Only Scan using matters_matter_pkey on matters_matter  (cost=0.28..0.38 rows=1 width=16) (actual time=0.008..0.008 rows=1 loops=1)
              Index Cond: (id = matters_mattermembership.matter_id)
              Heap Fetches: 1
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=36
Planning Time: 0.368 ms
Execution Time: 0.044 ms
```

### The page

The second query reads one page of reminders, with each reminder's delivery in the same query. The page size is 50, so the query asks for 51 rows to know if there is a next page.

```text
Limit  (cost=112.49..112.52 rows=9 width=263) (actual time=0.030..0.031 rows=9 loops=1)
  Buffers: shared hit=24
  ->  Sort  (cost=112.49..112.52 rows=9 width=263) (actual time=0.030..0.030 rows=9 loops=1)
        Sort Key: deadlines_reminder.send_at
        Sort Method: quicksort  Memory: 27kB
        Buffers: shared hit=24
        ->  Nested Loop Left Join  (cost=4.64..112.35 rows=9 width=263) (actual time=0.010..0.023 rows=9 loops=1)
              Buffers: shared hit=24
              ->  Bitmap Heap Scan on deadlines_reminder  (cost=4.36..37.63 rows=9 width=68) (actual time=0.004..0.005 rows=9 loops=1)
                    Recheck Cond: (deadline_id = '0c893dbc-c77a-4671-a6e0-b0bbf446e9b0'::uuid)
                    Heap Blocks: exact=1
                    Buffers: shared hit=3
                    ->  Bitmap Index Scan on deadlines_reminder_deadline_id_fc0a4d89  (cost=0.00..4.36 rows=9 width=0) (actual time=0.002..0.002 rows=12 loops=1)
                          Index Cond: (deadline_id = '0c893dbc-c77a-4671-a6e0-b0bbf446e9b0'::uuid)
                          Buffers: shared hit=2
              ->  Index Scan using deliveries_delivery_reminder_id_key on deliveries_delivery  (cost=0.29..8.30 rows=1 width=195) (actual time=0.002..0.002 rows=0 loops=9)
                    Index Cond: (reminder_id = deadlines_reminder.id)
                    Buffers: shared hit=21
Planning:
  Buffers: shared hit=18
Planning Time: 0.119 ms
Execution Time: 0.048 ms
```

The query finds the reminders through the index on `deadline_id`, then sorts them in memory by `send_at`. The sort is small, because a deadline has 3 reminders for each member. An index on `(deadline_id, send_at)` would remove the sort. At this size it is not worth one more index to write on each insert.

`rows=0 loops=9` on the delivery lookup is an average. 3 of the 9 reminders have a delivery.
