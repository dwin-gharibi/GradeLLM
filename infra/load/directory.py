from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
from time import perf_counter
from urllib.parse import urlsplit
from uuid import UUID

import django

MAIN = UUID(int=1)
OTHER = UUID(int=2)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def populate(connection, learner, rows):
    table = connection.ops.quote_name(learner._meta.db_table)
    with connection.cursor() as sql:
        sql.execute("SET LOCAL lock_timeout = '5s'")
        sql.execute("SET LOCAL statement_timeout = '240s'")
        sql.execute("SET LOCAL work_mem = '32MB'")
        sql.execute("SET LOCAL max_parallel_workers_per_gather = 0")
        sql.execute(
            f"CREATE TEMPORARY TABLE {table} (LIKE {table} INCLUDING ALL) ON COMMIT DROP"
        )
        sql.execute("SET LOCAL search_path TO pg_temp, pg_catalog")
        sql.execute(
            """
            SELECT c.relpersistence = 't' AND c.relnamespace = pg_my_temp_schema(),
                   (SELECT count(*) FROM pg_index WHERE indrelid = c.oid)
              FROM pg_class c WHERE c.oid = to_regclass(%s)
            """,
            [table],
        )
        temp, indexes = sql.fetchone()
        require(temp and indexes > 0, "Expected an indexed session-local learner table")
        sql.execute(
            f"""
            INSERT INTO pg_temp.{table}
                (id, tenant_id, created_at, updated_at, display_name, email, external_ids, metadata)
            SELECT md5('learner-' || n::text)::uuid,
                   CASE WHEN mod(n, 10) = 0 THEN %s::uuid ELSE %s::uuid END,
                   TIMESTAMPTZ '2025-01-01 00:00:00+00',
                   TIMESTAMPTZ '2025-01-01 00:00:00+00',
                   'Learner ' || mod(n, 5000)::text, n::text || '@example.invalid',
                   '{{}}'::jsonb, '{{}}'::jsonb
              FROM generate_series(1, %s::integer) AS g(n)
            """,
            [OTHER, MAIN, rows],
        )
        require(sql.rowcount == rows, "Unexpected insert count")
        sql.execute(f"ANALYZE pg_temp.{table}")
        sql.execute("SELECT pg_total_relation_size(to_regclass(%s))", [table])
        return {"indexes": indexes, "table_and_indexes_bytes": sql.fetchone()[0]}


def benchmark(connection, learner, args):
    from django.test import RequestFactory
    from rest_framework.request import Request

    from gradellm.api.pagination import DirectoryPagination

    factory = RequestFactory()
    size = args.page_size
    total = args.rows - args.rows // 10
    page = 1 + (total * 9 // 10) // size
    offset = (page - 1) * size
    qs = learner.objects.using(connection.alias).filter(tenant_id=MAIN).order_by("id")
    other = learner.objects.using(connection.alias).filter(tenant_id=OTHER)
    require(other.count() == args.rows // 10, "Secondary tenant count mismatch")
    path = f"/api/v1/learners/?page_size={size}&ordering=id"

    def fetch(url, source=qs):
        queries = []

        def capture(execute, sql, params, many, context):
            queries.append(sql.upper())
            return execute(sql, params, many, context)

        request = Request(factory.get(urlsplit(url).path + "?" + urlsplit(url).query))
        paginator = DirectoryPagination()
        with connection.execute_wrapper(capture):
            start = perf_counter()
            rows = paginator.paginate_queryset(source.all(), request)
            response = paginator.get_paginated_response(rows).data
            elapsed = (perf_counter() - start) * 1000
        ids = [row.pk for row in rows]
        require(
            len(ids) == size and ids == sorted(set(ids)), "Invalid page order or size"
        )
        require(all(row.tenant_id == MAIN for row in rows), "Tenant isolation failure")
        if "pagination=cursor" in url:
            require(
                "count" not in response and len(queries) == 1, "Unexpected cursor query"
            )
            require(
                "OFFSET" not in queries[0] and "COUNT(" not in queries[0], "Cursor scan"
            )
        else:
            require(response["count"] == total, "Primary tenant count mismatch")
            require(
                any("OFFSET" in query for query in queries), "Missing numbered offset"
            )
        return ids, response, elapsed, len(queries)

    start = perf_counter()
    anchor = qs.values_list("id", flat=True)[offset - size]
    previous, link, _, _ = fetch(path + "&pagination=cursor", qs.filter(pk__gte=anchor))
    setup_ms = (perf_counter() - start) * 1000
    urls = {"numbered": path + f"&page={page}", "cursor": link["next"]}
    expected, _, _, _ = fetch(urls["numbered"])
    current, links, _, _ = fetch(urls["cursor"])
    require(previous[-1] < current[0] and current == expected, "Cursor page mismatch")
    require(fetch(links["previous"])[0] == previous, "Reverse traversal mismatch")

    timings = {key: [] for key in urls}
    counts = {}
    for trial in range(args.repeats):
        for key in list(urls) if trial % 2 == 0 else list(reversed(urls)):
            ids, _, elapsed, counts[key] = fetch(urls[key])
            require(ids == expected, "Non-deterministic page")
            timings[key].append(round(elapsed, 3))
    return {
        "tenant_rows": [total, args.rows - total],
        "page": page,
        "offset": offset,
        "anchor_setup_ms_excluded": round(setup_ms, 3),
        "sql_statements_per_page": counts,
        "samples_ms": timings,
        "median_ms": {
            key: statistics.median(values) for key, values in timings.items()
        },
        "page_sha256": hashlib.sha256(
            b"".join(pk.bytes for pk in expected)
        ).hexdigest(),
        "checks": "tenant counts, page isolation, stable IDs, forward and reverse traversal",
    }


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Single-session learner paging benchmark for a disposable, migrated PostgreSQL sandbox.\n"
            "\n"
            "From the repository root export DATABASE_URL for the sandbox and run\n"
            "\n"
            "    PYTHONPATH=backend DJANGO_SETTINGS_MODULE=config.settings.test "
            "      python infra/load/directory.py --rows 1000000 --page-size 100 --repeats 3\n"
            "\n"
            "Requires permission to create temporary tables. Reserve at least 1 GiB of free\n"
            "disk. Only schema metadata is copied. No persistent application rows are read\n"
            "or written. Results measure ORM paging on warm data in one session, excluding\n"
            "serialization, HTTP, authentication, concurrent load and the cost of walking\n"
            "to the supplied cursor. A cursor cannot jump directly to an arbitrary page.\n"
        )
    )
    parser.add_argument("--rows", type=int, default=1_000_000)
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if not (
        1 <= args.page_size <= 200 and 12 * args.page_size <= args.rows <= 1_000_000
    ):
        parser.error(
            "Use a page size of 1–200 and between 12 pages and 1,000,000 total rows"
        )
    if not 1 <= args.repeats <= 20:
        parser.error("Use 1–20 repeats")
    if not os.getenv("DJANGO_SETTINGS_MODULE") or not os.getenv("DATABASE_URL"):
        parser.error(
            "Set DJANGO_SETTINGS_MODULE and DATABASE_URL for the migrated sandbox"
        )
    django.setup()
    from django.db import connection, transaction
    from django.test import override_settings

    from gradellm.submissions.models import Learner

    require(connection.vendor == "postgresql", "PostgreSQL required")
    start = perf_counter()
    with override_settings(ALLOWED_HOSTS=["testserver"]), transaction.atomic():
        report = populate(connection, Learner, args.rows)
        report["setup_seconds"] = round(perf_counter() - start, 3)
        report.update(
            vars(args),
            postgresql=connection.pg_version,
            django=django.get_version(),
            scope="Single session, warm ORM pagination only. Not a concurrency test.",
        )
        report.update(benchmark(connection, Learner, args))
        transaction.set_rollback(True)
    report["wall_seconds"] = round(perf_counter() - start, 3)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
