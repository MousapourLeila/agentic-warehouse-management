"""Tests for MCP server tool handlers."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "src"))

from warehouse.mcp_server import services  # noqa: E402
from warehouse.mcp_server.schemas import CreateOrderRequest, TransferStockRequest  # noqa: E402


@pytest.fixture
def db_conn(tmp_path, monkeypatch):
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("WAREHOUSE_DB_PATH", str(db_file))

    # Re-import config path after env override
    from warehouse.config import get_db_path

    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(
        """
        CREATE TABLE warehouse (
            id INTEGER PRIMARY KEY, name TEXT, location TEXT, capacity INTEGER, created_at TEXT
        );
        CREATE TABLE product (
            id INTEGER PRIMARY KEY, name TEXT, sku TEXT UNIQUE, category TEXT,
            unit_price REAL, reorder_threshold INTEGER, created_at TEXT
        );
        CREATE TABLE inventory_item (
            id INTEGER PRIMARY KEY, warehouse_id INTEGER, product_id INTEGER,
            quantity INTEGER, last_restocked_at TEXT, updated_at TEXT
        );
        CREATE TABLE "order" (
            id INTEGER PRIMARY KEY, product_id INTEGER, quantity INTEGER,
            status TEXT, destination TEXT, created_at TEXT, updated_at TEXT
        );
        CREATE TABLE shipment (
            id INTEGER PRIMARY KEY, order_id INTEGER, warehouse_id INTEGER,
            status TEXT, shipped_at TEXT, delivered_at TEXT
        );
        INSERT INTO warehouse VALUES (1, 'East', 'NY', 1000, '2024-01-01');
        INSERT INTO warehouse VALUES (2, 'West', 'CA', 1000, '2024-01-01');
        INSERT INTO product VALUES (1, 'Widget', 'W-1', 'electronics', 9.99, 10, '2024-01-01');
        INSERT INTO inventory_item VALUES (1, 1, 1, 50, NULL, '2024-01-01');
        INSERT INTO inventory_item VALUES (2, 2, 1, 5, NULL, '2024-01-01');
        """
    )
    conn.commit()
    yield conn
    conn.close()


def test_create_order_success(db_conn):
    req = CreateOrderRequest(product_id=1, quantity=2, destination="Boston")
    result = services.create_order_service(db_conn, req)
    assert result.ok is True
    assert result.data.status == "pending"


def test_transfer_stock_insufficient(db_conn):
    req = TransferStockRequest(
        product_id=1,
        from_warehouse_id=2,
        to_warehouse_id=1,
        quantity=100,
    )
    result = services.transfer_stock_service(db_conn, req)
    assert result.ok is False
    assert result.error.type == "business_rule_violation"


def test_list_warehouses(db_conn):
    result = services.list_warehouses_service(db_conn, None)
    assert result.ok is True
    assert len(result.data) == 2
