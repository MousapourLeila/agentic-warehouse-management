from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

if TYPE_CHECKING:
    from app.persistence.db import CompatConnection

from app.models import (
    GetProductDetailsResponse,
    InventoryEntry,
    LowStockEntry,
    OrderDto,
    ProductDetail,
    ProductInventoryByWarehouse,
    ProductSummary,
    WarehouseStats,
    WarehouseSummary,
)
from app.schemas import (
    CreateOrderRequest,
    RecordShipmentRequest,
    SearchProductsRequest,
    TransferStockRequest,
    error,
    success,
)


def search_products_service(conn: "CompatConnection", req: SearchProductsRequest):
    cur = conn.cursor()

    base_query = """
        SELECT
            p.id,
            p.name,
            p.sku,
            p.category,
            p.unit_price,
            p.reorder_threshold,
            COALESCE(SUM(i.quantity), 0) AS total_quantity
        FROM product p
        LEFT JOIN inventory_item i ON i.product_id = p.id
    """
    where_clauses = []
    params: list[object] = []

    if req.category:
        where_clauses.append("p.category = ?")
        params.append(req.category)

    if req.keyword:
        where_clauses.append("(LOWER(p.name) LIKE ? OR LOWER(p.sku) LIKE ?)")
        kw = f"%{req.keyword.lower()}%"
        params.extend([kw, kw])

    if where_clauses:
        base_query += " WHERE " + " AND ".join(where_clauses)

    base_query += " GROUP BY p.id"

    if req.below_reorder_threshold:
        base_query = f"SELECT * FROM ({base_query}) WHERE total_quantity < reorder_threshold"

    cur.execute(base_query, params)
    rows = cur.fetchall()

    products: List[ProductSummary] = []
    for row in rows:
        products.append(
            ProductSummary(
                id=row["id"],
                name=row["name"],
                sku=row["sku"],
                category=row["category"],
                unit_price=row["unit_price"],
                reorder_threshold=row["reorder_threshold"],
                total_quantity=row["total_quantity"],
            )
        )
    return success(products)


def get_product_details_service(conn: "CompatConnection", product_id: int):
    cur = conn.cursor()
    cur.execute("SELECT * FROM product WHERE id = ?", (product_id,))
    product = cur.fetchone()
    if not product:
        return error("not_found", f"Product with id={product_id} was not found.")

    cur.execute(
        """
        SELECT
            w.id AS warehouse_id,
            w.name AS warehouse_name,
            w.location,
            i.quantity,
            i.last_restocked_at,
            i.updated_at
        FROM inventory_item i
        JOIN warehouse w ON w.id = i.warehouse_id
        WHERE i.product_id = ?
        ORDER BY w.id
        """,
        (product_id,),
    )
    rows = cur.fetchall()

    entries: List[ProductInventoryByWarehouse] = []
    for row in rows:
        entries.append(
            ProductInventoryByWarehouse(
                warehouse_id=row["warehouse_id"],
                warehouse_name=row["warehouse_name"],
                location=row["location"],
                quantity=row["quantity"],
                last_restocked_at=row["last_restocked_at"],
                updated_at=row["updated_at"],
            )
        )

    dto = GetProductDetailsResponse(
        product=ProductDetail(
            id=product["id"],
            name=product["name"],
            sku=product["sku"],
            category=product["category"],
            unit_price=product["unit_price"],
            reorder_threshold=product["reorder_threshold"],
            created_at=product["created_at"],
        ),
        inventory_by_warehouse=entries,
    )
    return success(dto)


def check_inventory_service(
    conn: "CompatConnection", warehouse_id: int, product_id: Optional[int]
):
    cur = conn.cursor()
    cur.execute("SELECT * FROM warehouse WHERE id = ?", (warehouse_id,))
    warehouse = cur.fetchone()
    if not warehouse:
        return error("not_found", f"Warehouse with id={warehouse_id} was not found.")

    params: list[object] = [warehouse_id]
    query = """
        SELECT
            i.product_id,
            p.name AS product_name,
            p.sku,
            p.category,
            i.quantity,
            p.reorder_threshold,
            i.last_restocked_at,
            i.updated_at
        FROM inventory_item i
        JOIN product p ON p.id = i.product_id
        WHERE i.warehouse_id = ?
    """
    if product_id is not None:
        query += " AND i.product_id = ?"
        params.append(product_id)

    cur.execute(query, params)
    rows = cur.fetchall()

    if product_id is not None and not rows:
        return error(
            "not_found",
            f"Product with id={product_id} has no inventory record in warehouse {warehouse_id}.",
        )

    inventory: List[InventoryEntry] = []
    for row in rows:
        inventory.append(
            InventoryEntry(
                product_id=row["product_id"],
                product_name=row["product_name"],
                sku=row["sku"],
                category=row["category"],
                quantity=row["quantity"],
                reorder_threshold=row["reorder_threshold"],
                last_restocked_at=row["last_restocked_at"],
                updated_at=row["updated_at"],
            )
        )

    return success(
        {
            "warehouse": WarehouseSummary(
                id=warehouse["id"],
                name=warehouse["name"],
                location=warehouse["location"],
                capacity=warehouse["capacity"],
                created_at=warehouse["created_at"],
            ),
            "inventory": inventory,
        }
    )


def create_order_service(conn: "CompatConnection", req: CreateOrderRequest):
    if req.quantity <= 0:
        return error(
            "invalid_input",
            "Quantity must be greater than zero.",
            {"quantity": req.quantity},
        )
    if not req.destination:
        return error("invalid_input", "Destination must be a non-empty string.")

    cur = conn.cursor()
    cur.execute("SELECT * FROM product WHERE id = ?", (req.product_id,))
    product = cur.fetchone()
    if not product:
        return error("not_found", f"Product with id={req.product_id} was not found.")

    now = datetime.utcnow().isoformat()
    cur.execute(
        """
        INSERT INTO "order" (product_id, quantity, status, destination, created_at, updated_at)
        VALUES (?, ?, 'pending', ?, ?, ?)
        """,
        (req.product_id, req.quantity, req.destination, now, now),
    )
    order_id = cur.lastrowid
    cur.execute('SELECT * FROM "order" WHERE id = ?', (order_id,))
    order = cur.fetchone()

    dto = OrderDto(
        id=order["id"],
        product_id=order["product_id"],
        quantity=order["quantity"],
        status=order["status"],
        destination=order["destination"],
        created_at=order["created_at"],
        updated_at=order["updated_at"],
    )
    return success(dto)


def update_order_status_service(conn: "CompatConnection", order_id: int, status: str):
    allowed = {"pending", "processing", "shipped", "delivered", "cancelled"}
    if status not in allowed:
        return error(
            "invalid_input",
            f"Status '{status}' is not valid.",
            {"allowed_statuses": sorted(allowed)},
        )

    cur = conn.cursor()
    cur.execute('SELECT * FROM "order" WHERE id = ?', (order_id,))
    order = cur.fetchone()
    if not order:
        return error("not_found", f"Order with id={order_id} was not found.")

    now = datetime.utcnow().isoformat()
    cur.execute(
        'UPDATE "order" SET status = ?, updated_at = ? WHERE id = ?',
        (status, now, order_id),
    )
    cur.execute('SELECT * FROM "order" WHERE id = ?', (order_id,))
    updated = cur.fetchone()

    dto = OrderDto(
        id=updated["id"],
        product_id=updated["product_id"],
        quantity=updated["quantity"],
        status=updated["status"],
        destination=updated["destination"],
        created_at=updated["created_at"],
        updated_at=updated["updated_at"],
    )
    return success(dto)


def transfer_stock_service(conn: "CompatConnection", req: TransferStockRequest):
    if req.from_warehouse_id == req.to_warehouse_id:
        return error(
            "invalid_input",
            "Source and destination warehouse must be different.",
        )
    if req.quantity <= 0:
        return error(
            "invalid_input",
            "Quantity must be greater than zero.",
            {"quantity": req.quantity},
        )

    cur = conn.cursor()

    cur.execute("SELECT * FROM product WHERE id = ?", (req.product_id,))
    product = cur.fetchone()
    if not product:
        return error("not_found", f"Product with id={req.product_id} was not found.")

    cur.execute("SELECT * FROM warehouse WHERE id = ?", (req.from_warehouse_id,))
    from_wh = cur.fetchone()
    if not from_wh:
        return error(
            "not_found",
            f"Source warehouse with id={req.from_warehouse_id} was not found.",
        )

    cur.execute("SELECT * FROM warehouse WHERE id = ?", (req.to_warehouse_id,))
    to_wh = cur.fetchone()
    if not to_wh:
        return error(
            "not_found",
            f"Destination warehouse with id={req.to_warehouse_id} was not found.",
        )

    cur.execute(
        """
        SELECT * FROM inventory_item
        WHERE warehouse_id = ? AND product_id = ?
        """,
        (req.from_warehouse_id, req.product_id),
    )
    from_inv = cur.fetchone()
    if not from_inv or from_inv["quantity"] < req.quantity:
        available = from_inv["quantity"] if from_inv else 0
        return error(
            "business_rule_violation",
            "Insufficient stock in source warehouse.",
            {
                "requested_quantity": req.quantity,
                "available_quantity": available,
                "warehouse_id": req.from_warehouse_id,
            },
        )

    cur.execute(
        """
        SELECT * FROM inventory_item
        WHERE warehouse_id = ? AND product_id = ?
        """,
        (req.to_warehouse_id, req.product_id),
    )
    to_inv = cur.fetchone()
    now = datetime.utcnow().isoformat()

    new_source_qty = from_inv["quantity"] - req.quantity
    cur.execute(
        "UPDATE inventory_item SET quantity = ?, updated_at = ? WHERE id = ?",
        (new_source_qty, now, from_inv["id"]),
    )

    if to_inv:
        new_dest_qty = to_inv["quantity"] + req.quantity
        cur.execute(
            "UPDATE inventory_item SET quantity = ?, last_restocked_at = ?, updated_at = ? WHERE id = ?",
            (new_dest_qty, now, now, to_inv["id"]),
        )
    else:
        cur.execute(
            """
            INSERT INTO inventory_item (warehouse_id, product_id, quantity, last_restocked_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (req.to_warehouse_id, req.product_id, req.quantity, now, now),
        )

    return success(
        {
            "product_id": req.product_id,
            "from_warehouse": WarehouseSummary(
                id=from_wh["id"],
                name=from_wh["name"],
                location=from_wh["location"],
                capacity=from_wh["capacity"],
                created_at=from_wh["created_at"],
            ),
            "to_warehouse": WarehouseSummary(
                id=to_wh["id"],
                name=to_wh["name"],
                location=to_wh["location"],
                capacity=to_wh["capacity"],
                created_at=to_wh["created_at"],
            ),
            "moved_quantity": req.quantity,
        }
    )


def record_shipment_service(conn: "CompatConnection", req: RecordShipmentRequest):
    cur = conn.cursor()

    cur.execute('SELECT * FROM "order" WHERE id = ?', (req.order_id,))
    order = cur.fetchone()
    if not order:
        return error("not_found", f"Order with id={req.order_id} was not found.")

    cur.execute("SELECT * FROM warehouse WHERE id = ?", (req.warehouse_id,))
    warehouse = cur.fetchone()
    if not warehouse:
        return error(
            "not_found",
            f"Warehouse with id={req.warehouse_id} was not found.",
        )

    now = datetime.utcnow().isoformat()
    cur.execute(
        """
        INSERT INTO shipment (order_id, warehouse_id, status, shipped_at, delivered_at)
        VALUES (?, ?, 'in_transit', ?, NULL)
        """,
        (req.order_id, req.warehouse_id, now),
    )
    shipment_id = cur.lastrowid

    if order["status"] in ("pending", "processing"):
        cur.execute(
            'UPDATE "order" SET status = ?, updated_at = ? WHERE id = ?',
            ("shipped", now, req.order_id),
        )
        cur.execute('SELECT * FROM "order" WHERE id = ?', (req.order_id,))
        order = cur.fetchone()

    return success(
        {
            "shipment": {
                "id": shipment_id,
                "order_id": req.order_id,
                "warehouse_id": req.warehouse_id,
                "status": "in_transit",
                "shipped_at": now,
                "delivered_at": None,
            },
            "order": OrderDto(
                id=order["id"],
                product_id=order["product_id"],
                quantity=order["quantity"],
                status=order["status"],
                destination=order["destination"],
                created_at=order["created_at"],
                updated_at=order["updated_at"],
            ),
        }
    )


def get_warehouse_summary_service(conn: "CompatConnection", warehouse_id: int):
    cur = conn.cursor()

    cur.execute("SELECT * FROM warehouse WHERE id = ?", (warehouse_id,))
    warehouse = cur.fetchone()
    if not warehouse:
        return error("not_found", f"Warehouse with id={warehouse_id} was not found.")

    cur.execute(
        """
        SELECT
            COUNT(DISTINCT product_id) AS distinct_products,
            COALESCE(SUM(quantity), 0) AS total_units
        FROM inventory_item
        WHERE warehouse_id = ?
        """,
        (warehouse_id,),
    )
    stats = cur.fetchone()
    distinct_products = stats["distinct_products"] if stats else 0
    total_units = stats["total_units"] if stats else 0
    capacity = warehouse["capacity"]
    utilization = float(total_units) / float(capacity) if capacity > 0 else 0.0

    return success(
        WarehouseStats(
            warehouse=WarehouseSummary(
                id=warehouse["id"],
                name=warehouse["name"],
                location=warehouse["location"],
                capacity=warehouse["capacity"],
                created_at=warehouse["created_at"],
            ),
            distinct_products=int(distinct_products),
            total_units=int(total_units),
            utilization=utilization,
        )
    )


def list_warehouses_service(conn: "CompatConnection", location: Optional[str]):
    cur = conn.cursor()
    if location:
        like = f"%{location.lower()}%"
        cur.execute(
            "SELECT * FROM warehouse WHERE LOWER(location) LIKE ? ORDER BY id",
            (like,),
        )
    else:
        cur.execute("SELECT * FROM warehouse ORDER BY id")
    rows = cur.fetchall()

    return success(
        [
            WarehouseSummary(
                id=row["id"],
                name=row["name"],
                location=row["location"],
                capacity=row["capacity"],
                created_at=row["created_at"],
            )
            for row in rows
        ]
    )


def get_low_stock_report_service(conn: "CompatConnection", warehouse_id: Optional[int]):
    cur = conn.cursor()

    params: list[object] = []
    where_clause = ""
    if warehouse_id is not None:
        where_clause = "WHERE i.warehouse_id = ?"
        params.append(warehouse_id)

    query = f"""
        SELECT
            p.id AS product_id,
            p.name,
            p.sku,
            p.category,
            p.reorder_threshold,
            COALESCE(SUM(i.quantity), 0) AS total_quantity
        FROM product p
        LEFT JOIN inventory_item i ON i.product_id = p.id
        {where_clause}
        GROUP BY p.id
        HAVING total_quantity < p.reorder_threshold
        ORDER BY total_quantity ASC
    """
    cur.execute(query, params)
    rows = cur.fetchall()
    entries: List[LowStockEntry] = []
    for row in rows:
        entries.append(
            LowStockEntry(
                product_id=row["product_id"],
                name=row["name"],
                sku=row["sku"],
                category=row["category"],
                reorder_threshold=row["reorder_threshold"],
                total_quantity=row["total_quantity"],
            )
        )
    return success(entries)

