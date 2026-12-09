"""PostgreSQL connector adapter (read-only).

Every session is opened read-only with a statement timeout. Table and column
names are taken from information_schema and quoted as identifiers, so callers
can only read tables that discovery found; no SQL is accepted from outside.
"""
from __future__ import annotations

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from app.integrations.base import ConnectorError, DatasetInfo, FieldInfo, TestResult, Timer, to_jsonable

_PG_TYPES = {
    "smallint": "integer", "integer": "integer", "bigint": "integer",
    "numeric": "number", "decimal": "number", "real": "number", "double precision": "number", "money": "number",
    "boolean": "boolean",
    "timestamp without time zone": "datetime", "timestamp with time zone": "datetime", "date": "datetime",
    "json": "object", "jsonb": "object", "ARRAY": "array",
}


class PostgresAdapter:
    def __init__(self, settings: dict, secrets: dict, *, timeout: float = 10.0):
        self.host = settings.get("host")
        self.port = int(settings.get("port") or 5432)
        self.database = settings.get("database")
        self.username = settings.get("username")
        self.schema = settings.get("schema") or "public"
        self.sslmode = settings.get("sslmode") or "prefer"
        self.password = secrets.get("password")
        self.timeout = timeout

    def _connect(self) -> psycopg.Connection:
        try:
            conn = psycopg.connect(
                host=self.host, port=self.port, dbname=self.database, user=self.username, password=self.password,
                sslmode=self.sslmode, connect_timeout=max(1, int(self.timeout)), application_name="nexora-connector",
                options=f"-c default_transaction_read_only=on -c statement_timeout={int(self.timeout * 1000)}",
                row_factory=dict_row,
            )
        except psycopg.OperationalError as exc:
            raise _classify(exc) from None
        conn.read_only = True
        return conn

    def test_connection(self) -> TestResult:
        with Timer() as t:
            with self._connect() as conn:
                version = conn.execute("SHOW server_version").fetchone()["server_version"]
                exists = conn.execute(
                    "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s", (self.schema,)
                ).fetchone()
        if not exists:
            raise ConnectorError(f"Connected, but schema '{self.schema}' was not found or is not visible to this user.",
                                 kind="not_found")
        return TestResult(ok=True, message=f"Connected to PostgreSQL {version}.", latency_ms=t.ms,
                          details={"server_version": version, "schema": self.schema})

    def discover(self) -> list[DatasetInfo]:
        with self._connect() as conn:
            tables = conn.execute(
                """SELECT table_name FROM information_schema.tables
                   WHERE table_schema = %s AND table_type IN ('BASE TABLE', 'VIEW') ORDER BY table_name""",
                (self.schema,),
            ).fetchall()
            out: list[DatasetInfo] = []
            for row in tables:
                table = row["table_name"]
                if not _has_select(conn, self.schema, table):
                    continue
                cols = conn.execute(
                    """SELECT column_name, data_type, is_nullable FROM information_schema.columns
                       WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position""",
                    (self.schema, table),
                ).fetchall()
                # pg_catalog, not information_schema: the latter hides constraints from read-only users.
                keys = [r["attname"] for r in conn.execute(
                    """SELECT a.attname FROM pg_index i
                       JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
                       WHERE i.indrelid = (quote_ident(%s) || '.' || quote_ident(%s))::regclass AND i.indisprimary
                       ORDER BY array_position(i.indkey, a.attnum)""",
                    (self.schema, table),
                ).fetchall()]
                count = conn.execute(
                    sql.SQL("SELECT count(*) AS n FROM {}.{}").format(sql.Identifier(self.schema), sql.Identifier(table))
                ).fetchone()["n"]
                fields = [
                    FieldInfo(name=c["column_name"], type=_PG_TYPES.get(c["data_type"], "string"),
                              required=c["is_nullable"] == "NO", nullable=c["is_nullable"] == "YES",
                              observed_types=[c["data_type"]])
                    for c in cols
                ]
                out.append(DatasetInfo(name=table, kind="table", fields=fields, key_fields=keys, record_count=count))
            return out

    def fetch_records(self, dataset: str, limit: int) -> list[dict]:
        with self._connect() as conn:
            known = conn.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s",
                (self.schema, dataset),
            ).fetchone()
            if not known:
                raise ConnectorError(f"Table '{self.schema}.{dataset}' no longer exists.", kind="not_found")
            query = sql.SQL("SELECT * FROM {}.{} LIMIT %s").format(sql.Identifier(self.schema), sql.Identifier(dataset))
            try:
                rows = conn.execute(query, (limit,)).fetchall()
            except psycopg.errors.InsufficientPrivilege:
                raise ConnectorError(f"The connector user cannot read '{self.schema}.{dataset}'.", kind="auth") from None
            except psycopg.errors.QueryCanceled:
                raise ConnectorError("The source took too long to respond.", kind="timeout") from None
            return [to_jsonable(dict(r)) for r in rows]


def _has_select(conn: psycopg.Connection, schema: str, table: str) -> bool:
    row = conn.execute("SELECT has_table_privilege(quote_ident(%s) || '.' || quote_ident(%s), 'SELECT') AS ok",
                       (schema, table)).fetchone()
    return bool(row and row["ok"])


def _classify(exc: Exception) -> ConnectorError:
    text = str(exc).lower()
    if "password authentication failed" in text or "authentication failed" in text or "no password supplied" in text:
        return ConnectorError("Authentication failed. Check the username and password.", kind="auth")
    if "does not exist" in text and "database" in text:
        return ConnectorError("The database does not exist on this server.", kind="not_found")
    if "timeout" in text or "timed out" in text:
        return ConnectorError("Timed out connecting to the database server.", kind="timeout")
    if "could not translate host name" in text or "name or service not known" in text:
        return ConnectorError("The database host name could not be resolved.", kind="unreachable")
    if "connection refused" in text or "could not connect" in text or "connection failed" in text:
        return ConnectorError("Could not reach the database server. Check the host and port.", kind="unreachable")
    return ConnectorError("Could not connect to the database server.", kind="unreachable")
