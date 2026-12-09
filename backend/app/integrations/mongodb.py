"""MongoDB connector adapter (read-only).

Only find() with an empty filter and a limit is used. Collections are discovered
with list_collection_names and fields are inferred from a sample of documents.
"""
from __future__ import annotations

from pymongo import MongoClient
from pymongo.errors import (
    ConfigurationError, ConnectionFailure, ExecutionTimeout, NetworkTimeout, OperationFailure,
    ServerSelectionTimeoutError,
)

from app.integrations.base import ConnectorError, DatasetInfo, TestResult, Timer, infer_fields, to_jsonable


class MongoAdapter:
    def __init__(self, settings: dict, secrets: dict, *, timeout: float = 10.0, sample_size: int = 200):
        self.host = settings.get("host")
        self.port = int(settings.get("port") or 27017)
        self.database = settings.get("database")
        self.username = settings.get("username") or None
        self.auth_source = settings.get("auth_source") or self.database
        self.tls = bool(settings.get("tls"))
        self.password = secrets.get("password")
        self.timeout_ms = int(timeout * 1000)
        self.sample_size = sample_size

    def _client(self) -> MongoClient:
        kwargs = dict(
            host=self.host, port=self.port, tls=self.tls, appname="nexora-connector",
            serverSelectionTimeoutMS=self.timeout_ms, connectTimeoutMS=self.timeout_ms, socketTimeoutMS=self.timeout_ms,
            readPreference="secondaryPreferred",
        )
        if self.username:
            kwargs.update(username=self.username, password=self.password, authSource=self.auth_source)
        try:
            return MongoClient(**kwargs)
        except ConfigurationError:
            raise ConnectorError("The MongoDB connection settings are invalid.", kind="invalid_config") from None

    def _run(self, fn):
        client = self._client()
        try:
            return fn(client)
        except OperationFailure as exc:
            if exc.code in (18, 8000) or "auth" in str(exc).lower():
                raise ConnectorError("Authentication failed. Check the username, password and auth database.",
                                     kind="auth") from None
            if exc.code == 13:
                raise ConnectorError("The connector user is not allowed to read this database.", kind="auth") from None
            raise ConnectorError("MongoDB rejected the request.", kind="source_error") from None
        except (ExecutionTimeout, NetworkTimeout):
            raise ConnectorError("The source took too long to respond.", kind="timeout") from None
        except ServerSelectionTimeoutError:
            raise ConnectorError("Could not reach the MongoDB server. Check the host and port.", kind="unreachable") from None
        except ConnectionFailure:
            raise ConnectorError("Could not reach the MongoDB server.", kind="unreachable") from None
        finally:
            client.close()

    def test_connection(self) -> TestResult:
        def check(client: MongoClient):
            db = client[self.database]
            db.command("ping")
            names = db.list_collection_names()
            version = client.server_info().get("version", "unknown")
            return version, names

        with Timer() as t:
            version, names = self._run(check)
        return TestResult(ok=True, message=f"Connected to MongoDB {version}.", latency_ms=t.ms,
                          details={"server_version": version, "collections": len(names)})

    def discover(self) -> list[DatasetInfo]:
        def scan(client: MongoClient):
            db = client[self.database]
            out: list[DatasetInfo] = []
            for name in sorted(db.list_collection_names()):
                if name.startswith("system."):
                    continue
                coll = db[name]
                docs = [to_jsonable(d) for d in coll.find({}, limit=self.sample_size, max_time_ms=self.timeout_ms)]
                count = coll.estimated_document_count(maxTimeMS=self.timeout_ms)
                # A field counts as required when at least 90% of sampled documents carry it.
                # Documents that lack it will then show up as validation errors.
                fields = infer_fields(docs, require_threshold=0.9)
                out.append(DatasetInfo(name=name, kind="collection", fields=fields, key_fields=["_id"], record_count=count))
            return out

        return self._run(scan)

    def fetch_records(self, dataset: str, limit: int) -> list[dict]:
        def fetch(client: MongoClient):
            db = client[self.database]
            if dataset not in db.list_collection_names():
                raise ConnectorError(f"Collection '{dataset}' no longer exists.", kind="not_found")
            return [to_jsonable(d) for d in db[dataset].find({}, limit=limit, max_time_ms=self.timeout_ms)]

        return self._run(fetch)
