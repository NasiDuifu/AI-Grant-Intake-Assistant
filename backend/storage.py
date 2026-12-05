import os
from datetime import datetime

import psycopg2
from psycopg2 import sql

# How long a connection attempt may take. A database that cannot be
# reached therefore gives an
# error within this time instead of leaving the user waiting (SRS
# NFR-REL-2).
CONNECT_TIMEOUT_SECONDS = 10

# The only status a stored request can have. It is set here by the
# program,
# never by a value from a prompt or a model.
STATUS_SUBMITTED = "submitted"


# Opens a connection to the database. This is the only place that knows
# which database is used,
# so replacing the database changes no other module (SRS NFR-MNT-2).
# Input: none. The settings come from the environment (backend/.env,
# loaded by app.py):
# DB_HOST, DB_NAME, DB_USER, DB_PASSWORD (required) and DB_PORT. DB_USER
# should be the limited
# account made by database/create_app_account.sql; when it is not set
# the program uses that
# account's usual name, never the postgres superuser (SRS NFR-SEC-3).
# Output: an open connection. Raises an error when the database cannot
# be reached in time.
def get_db_connection():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        database=os.getenv("DB_NAME", "grant_db"),
        user=os.getenv("DB_USER", "grant_app"),
        password=os.environ["DB_PASSWORD"],
        port=os.getenv("DB_PORT", "5432"),
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
    )


# Empty text is stored as NULL, not as ''
def _null_if_empty(value):
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


# The template's intake field names, in order. layout describes the
# template
# (see build_layout() in app.py).
def _intake_fields(layout):
    return list(layout["groups"]["intake"])


# The stored columns of one list group: its template fields, in order
def _columns(layout, group):
    return list(layout["groups"][group])


# The request exactly as it is saved: empty text becomes None, list
# items with
# no information at all are dropped, and columns that are not stored are
# left
# out. The package is built from this same copy, so it matches the saved
# row.
def as_stored(layout, grant_data):
    intake = grant_data.get("intake") or {}
    stored = {
        "intake": {
            field: _null_if_empty(intake.get(field))
            for field in _intake_fields(layout)
        }
    }

    for group in layout["list_groups"]:
        items = []
        for item in grant_data.get(group) or []:
            values = {
                column: _null_if_empty(item.get(column))
                for column in _columns(layout, group)
            }
            if all(value is None for value in values.values()):
                continue
            items.append(values)
        stored[group] = items

    return stored


# Save one submitted request: the intake row, its goals, budget items
# and
# partners, the readiness score (0 to 1), the submission date, the
# submitted
# status and the .docx package (None when no package could be built).
#
# Everything is written in ONE transaction. If any part fails, nothing
# is
# saved and the error is raised to the caller.
#
# A repeated submit from the same session updates that session's row
# instead
# of creating a second one, and replaces its package with the new one.
# The row is
# changed with a plain UPDATE first, because INSERT ... ON CONFLICT
# takes a number from the
# id counter before it sees the conflict, so every repeated submit used
# up an id and the next
# new request skipped a number.
#
# Returns the id of the intake_requests row.
def save_request(
    conn,
    layout,
    session_id,
    grant_data,
    readiness_score,
    submitted_at=None,
    package=None,
):
    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("session_id is required")
    if isinstance(readiness_score, bool) or not isinstance(
        readiness_score, (int, float)
    ):
        raise ValueError("readiness_score must be a number")
    if not 0 <= readiness_score <= 1:
        raise ValueError("readiness_score must be between 0 and 1")
    if package is not None and not isinstance(package, (bytes, bytearray)):
        raise ValueError("package must be bytes or None")

    intake_fields = _intake_fields(layout)
    stored = as_stored(layout, grant_data)
    intake_values = [stored["intake"][field] for field in intake_fields]
    submitted_at = submitted_at or datetime.now()
    package_value = None if package is None else psycopg2.Binary(package)

    submission_columns = [
        "status",
        "readiness_score",
        "submitted_at",
        "package",
    ]
    insert_columns = ["session_id"] + intake_fields + submission_columns
    update_columns = intake_fields + submission_columns

    upsert = sql.SQL("""
        INSERT INTO intake_requests ({columns})
        VALUES ({values})
        ON CONFLICT (session_id) DO UPDATE SET
            {updates},
            updated_at = now()
        RETURNING id
    """).format(
        columns=sql.SQL(", ").join(sql.Identifier(c) for c in insert_columns),
        values=sql.SQL(", ").join(sql.Placeholder() for _ in insert_columns),
        updates=sql.SQL(", ").join(
            sql.SQL("{c} = EXCLUDED.{c}").format(c=sql.Identifier(c))
            for c in update_columns
        ),
    )

    # The row of a session that submitted before, changed without using
    # up an id
    update = sql.SQL("""
        UPDATE intake_requests SET
            {updates},
            updated_at = now()
        WHERE session_id = %s
        RETURNING id
    """).format(
        updates=sql.SQL(", ").join(
            sql.SQL("{c} = %s").format(c=sql.Identifier(c))
            for c in update_columns
        ),
    )
    submission_values = [
        STATUS_SUBMITTED,
        readiness_score,
        submitted_at,
        package_value,
    ]

    # "with conn" commits if the block finishes and rolls back if it
    # raises
    with conn:
        with conn.cursor() as cur:
            # A repeated submit updates the session's row. Only a
            # session with no row yet is
            # inserted; the upsert stays as the safety net if two
            # submits of a new session race.
            cur.execute(
                update, intake_values + submission_values + [session_id]
            )
            row = cur.fetchone()
            if row is None:
                cur.execute(
                    upsert, [session_id] + intake_values + submission_values
                )
                row = cur.fetchone()
            request_id = row[0]

            for group in layout["list_groups"]:
                table = sql.Identifier(group)
                columns = _columns(layout, group)

                cur.execute(
                    sql.SQL("DELETE FROM {table} WHERE intake_id = %s").format(
                        table=table
                    ),
                    [request_id],
                )

                insert = sql.SQL(
                    "INSERT INTO {table} (intake_id, {columns}) VALUES (%s,"
                    " {values})"
                ).format(
                    table=table,
                    columns=sql.SQL(", ").join(
                        sql.Identifier(c) for c in columns
                    ),
                    values=sql.SQL(", ").join(
                        sql.Placeholder() for _ in columns
                    ),
                )

                for item in stored[group]:
                    cur.execute(
                        insert,
                        [request_id] + [item[column] for column in columns],
                    )

    return request_id


def _fetch_dicts(cur):
    names = [column.name for column in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


# Read one submitted request back out of the database, in the same shape
# as
# the grant state plus id, readiness_score and submitted_at.
# Returns None if there is no submitted request with this id.
def load_request(conn, layout, request_id):
    intake_fields = _intake_fields(layout)

    with conn:
        with conn.cursor() as cur:
            cur.execute(
                sql.SQL(
                    "SELECT id, readiness_score, submitted_at, {columns} "
                    "FROM intake_requests WHERE id = %s AND status = %s"
                ).format(
                    columns=sql.SQL(", ").join(
                        sql.Identifier(c) for c in intake_fields
                    )
                ),
                [request_id, STATUS_SUBMITTED],
            )
            rows = _fetch_dicts(cur)
            if not rows:
                return None

            row = rows[0]
            request = {
                "id": row["id"],
                "readiness_score": row["readiness_score"],
                "submitted_at": row["submitted_at"],
                "intake": {field: row[field] for field in intake_fields},
            }

            for group in layout["list_groups"]:
                cur.execute(
                    sql.SQL(
                        "SELECT {columns} FROM {table} WHERE intake_id = %s"
                        " ORDER BY id"
                    ).format(
                        columns=sql.SQL(", ").join(
                            sql.Identifier(c) for c in _columns(layout, group)
                        ),
                        table=sql.Identifier(group),
                    ),
                    [request_id],
                )
                request[group] = _fetch_dicts(cur)

    return request


# Return the stored package and what is needed to name the file, or None
# if
# the request does not exist, is not submitted, or has no package yet.
def get_package(conn, request_id):
    with conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, requesting_division, submitted_at, package FROM"
                " intake_requests WHERE id = %s AND status = %s AND package IS"
                " NOT NULL",
                [request_id, STATUS_SUBMITTED],
            )
            rows = _fetch_dicts(cur)

    if not rows:
        return None

    rows[0]["package"] = bytes(rows[0]["package"])
    return rows[0]


# Submitted requests for the dashboard, newest first
def list_submitted(conn):
    with conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, project_name, requesting_division,"
                " project_point_of_contact, request_type,"
                " total_funding_requested, readiness_score, submitted_at,"
                " package IS NOT NULL AS has_package FROM intake_requests"
                " WHERE status = %s ORDER BY submitted_at DESC, id DESC",
                [STATUS_SUBMITTED],
            )
            return _fetch_dicts(cur)
