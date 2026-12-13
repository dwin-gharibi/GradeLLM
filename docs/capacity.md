# Capacity

For a sequential directory export, use cursor pagination. For a screen that
needs a total or a jump to a specific page, keep numbered pagination.

The directory benchmark measures one database operation. The older API and
grading measurements used a much smaller fixture. The million-learner sizing
example estimates demand. None of these establishes how many simultaneous
users a deployment can serve.

## Directory pagination

A single Django session fetched the same 100 learners by two methods. In an
isolated OpenSandbox environment with 3 vCPUs and 5 GB of memory, PostgreSQL
15.20 and Django 5.2.20 shared resources with a running browser test suite.
The synthetic learner table contained 1,000,000 rows across two tenants,
900,000 in the queried tenant and 100,000 in the other.

The benchmark ordered the first tenant's learners by UUID (`id`) and fetched
page 8,101 at offset 810,000. Each median covers three timed reads after
warming both paths. The script alternated the order between trials.

| Method | SQL statements per page | Median elapsed time |
|---|---:|---:|
| Numbered page with count and offset | 2 | 5,200.989 ms |
| Cursor from the preceding page | 1 | 9.497 ms |

**The cursor timing assumes you already have the preceding page's link.**
Finding a starting ID at depth and fetching that preceding page took
4,586.6 ms, excluded from both medians. A cursor cannot jump to an arbitrary
page. A sequential export gets its next link as part of each page response.

Both methods returned the same 100 UUIDs in the same order. The script
checked both tenant counts, verified that every returned row belonged to the
selected tenant, followed the next link and used the previous link to recover
the preceding page. The cursor query used neither `COUNT` nor `OFFSET`.

These are warm ORM and paginator timings for learners only. They exclude
authentication, record serialization, HTTP and client rendering. The run
did not measure a full export, concurrent directory clients, submission
latency or end-to-end capacity.

### Using cursor links

Start an authenticated request with one of these paths.

```http
GET /api/v1/learners/?pagination=cursor&page_size=100&ordering=id
GET /api/v1/submissions/?pagination=cursor&page_size=100&ordering=id
```

Process `results`, then request the path and query string in `next` at your
configured API origin until `next` is `null`. Keep the same workspace and credentials. Use `previous` to go back.
Treat tokens as opaque. Cursor pages omit `count`, accept `id` or `-id`
ordering and cap `page_size` at 200. Omit `page` in cursor mode. The console
continues to use numbered pages by default.

### Reproducing the directory benchmark

Use a disposable, migrated PostgreSQL database with temporary table
privileges and at least 1 GiB of free disk. Set `BENCHMARK_DATABASE_URL`
to that instance. From the repository root with backend dependencies installed,
run the following in the isolated environment.

```bash
PYTHONPATH=backend DJANGO_SETTINGS_MODULE=config.settings.test \
  DATABASE_URL="$BENCHMARK_DATABASE_URL" \
  python infra/load/directory.py --rows 1000000 --page-size 100 --repeats 3
```

[The script](../infra/load/directory.py) copies the learner table definition
and indexes into a session-local temporary table. It generates synthetic
rows, analyzes the table and rolls back the transaction. It reads schema
metadata only from the persistent database. Save the JSON output with the
environment details to compare individual timings, setup costs, query counts
and the digest of the ordered page IDs across runs.

## API read path

These historical measurements used a shared 4-vCPU host running PostgreSQL
16, Redis 7 and Gunicorn with four workers and four threads per worker. The
reported fixture had one tenant, 301 runs, 301 released grades and 20,453
evidence rows.

| Historical scenario | Recorded HTTP requests | Reported HTTP failures | p95 latency |
|---|---:|---:|---:|
| Browsing | 9,457 | 0.00% | 70 ms |
| Deadline | 30,002 | 0.00% | 3.54 s |

The [current k6 profile](../infra/load/api.js) ramps browsing to 20 virtual
users, holds for two minutes and ramps down. The deadline scenario schedules
**iterations per second**. It ramps from 10 to 200 over one minute, holds
200 for one minute and ramps down over 30 seconds.

An iteration requests analytics, stats, the review queue and the run list.
If it finds a run, it also requests its detail, timeline and report. It then
waits one to three seconds. The target of 200 iterations/s would imply up to
1,400 application GETs/s if all iterations started and each made seven calls.
The actual rate depends on available virtual users, responses and latency.

The historical deadline p95 exceeded the current 2-second threshold. A zero
HTTP failure rate describes requests that ran. k6 can drop scheduled iterations
before they issue a request. Record `dropped_iterations`, achieved
`iterations` and `http_reqs` rates, latency percentiles and HTTP status codes
when repeating the profile. Check for 429 responses separately. An earlier
run found that a creation throttle was rejecting run-list requests.

To run the profile, use a disposable seeded deployment with a completed run
and report. Supply the API origin in `BASE_URL` and a test service key with
`analytics.read` and `run.read` in `API_KEY` through the load generator's
environment. From the repository root run `k6 run infra/load/api.js`. Check
the thresholds and achieved rates before using the result to size replicas.

## Grading throughput

A historical 20-submission fixture from `python manage.py seed_cohort --size 20`
used a deterministic judge and a local sandbox. Each process graded one
submission at a time.

| Step cache | Median | p95 | Throughput per process |
|---|---:|---:|---:|
| Disabled | 497 ms | 560 ms | 1.93 runs/s |
| Enabled | 235 ms | 302 ms | 4.12 runs/s |

The fixture reuses identical files across submissions. Distinct work may
have fewer cache hits. For a deployment estimate, measure the actual rubric,
judge panel and sandbox configuration with representative files. Track
queue wait time, provider latency, retries, cache hits and completions
separately.

## Sizing for a million learners

The following assumptions model **1,000,000 registered learners**. Change
them to match your submission calendar and measured request mix.

| Demand | Assumptions | Estimate |
|---|---|---:|
| Concurrent readers | 5% active at the same time | 50,000 readers |
| Read traffic | 50,000 × 6 requests every 30 seconds | 10,000 requests/s |
| Annual submissions | 1,000,000 × 20 per year | 20,000,000 |
| Busiest week | Half the annual volume, 10,000,000 submissions over 604,800 seconds | 16.53 submissions/s on average |
| In-flight judge calls | One call per submission lasting 30–60 seconds at that week's mean rate | About 496–993 calls |
| Annual evidence volume | One run per submission × about 68 evidence rows per run | About 1.36 billion rows |

The six-request screen is a planning assumption independent of the k6
iteration. Keep private analytics behind authorization. The application
already caches the tenant overview by tenant, database, time zone and day.
Do not put private analytics responses in a shared public CDN cache.

For peak grading demand, use the busiest submission interval you observe.
Multiply its arrival rate by the average number of calls per job and mean
call duration to estimate concurrent calls. Allow for retries, provider
quotas and any backlog that must clear before results are due.

The evidence estimate uses the historical ratio of 20,453 rows to 301 runs.
Regrades increase the run count. Measure bytes per row including indexes,
artifact sizes and the retention window before allocating storage. See
[operations](operations.md) for retention and backup procedures.
