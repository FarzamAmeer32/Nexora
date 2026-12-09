"""PostgreSQL and MongoDB adapters: connection failures produce safe, classified errors.
(Successful connections are covered by test_integration_sources.py against real servers.)"""
import pytest

from app.integrations.base import ConnectorError
from app.integrations.mongodb import MongoAdapter
from app.integrations.postgres import PostgresAdapter, _classify


def test_postgres_unreachable():
    a = PostgresAdapter({"host": "127.0.0.1", "port": 1, "database": "x", "username": "u", "sslmode": "disable"},
                        {"password": "super-secret"}, timeout=2)
    with pytest.raises(ConnectorError) as e:
        a.test_connection()
    assert e.value.kind == "unreachable"
    assert "super-secret" not in e.value.message


def test_postgres_error_classification():
    assert _classify(Exception('FATAL:  password authentication failed for user "u"')).kind == "auth"
    assert _classify(Exception('FATAL:  database "nope" does not exist')).kind == "not_found"
    assert _classify(Exception("could not translate host name \"db\" to address")).kind == "unreachable"
    assert _classify(Exception("connection timeout expired")).kind == "timeout"


def test_mongo_unreachable():
    a = MongoAdapter({"host": "127.0.0.1", "port": 1, "database": "sales", "username": "u"},
                     {"password": "super-secret"}, timeout=1)
    with pytest.raises(ConnectorError) as e:
        a.test_connection()
    assert e.value.kind == "unreachable"
    assert "super-secret" not in e.value.message
