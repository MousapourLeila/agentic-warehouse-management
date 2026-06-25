from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

from app.persistence import get_connection
from app.schemas import (
    CreateOrderRequest,
    EnvelopeError,
    EnvelopeSuccess,
    RecordShipmentRequest,
    SearchProductsRequest,
    TransferStockRequest,
    error,
)
from app.services import warehouse as services

app = FastMCP("Warehouse MCP Server", json_response=True)


def _handle_validation_error(exc: ValidationError) -> EnvelopeError:
    return error(
        "invalid_input",
        "Request body failed validation.",
        {"errors": exc.errors()},
    )


@app.tool()
def search_products(
    category: Optional[str] = None,
    keyword: Optional[str] = None,
    below_reorder_threshold: Optional[bool] = None,
) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this for product discovery and filtering before operational actions.
    Input: optional category, keyword (matches name/SKU), and low-stock flag.
    Output: a list of matching products; use get_product_details for one item.
    """
    try:
        req = SearchProductsRequest(
            category=category,
            keyword=keyword,
            below_reorder_threshold=below_reorder_threshold,
        )
    except ValidationError as exc:
        return _handle_validation_error(exc)

    with get_connection() as conn:
        return services.search_products_service(conn, req)


@app.tool()
def get_product_details(product_id: int) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this when you already know a product_id and need complete context.
    Input: product_id.
    Output: product fields plus inventory_by_warehouse across all locations.
    """
    with get_connection() as conn:
        return services.get_product_details_service(conn, product_id)


@app.tool()
def check_inventory(
    warehouse_id: int,
    product_id: Optional[int] = None,
) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this to inspect stock at a specific warehouse before shipping/transfers.
    Input: required warehouse_id, optional product_id for a single item lookup.
    Output: warehouse metadata and inventory rows for that warehouse.
    """
    with get_connection() as conn:
        return services.check_inventory_service(conn, warehouse_id, product_id)


@app.tool()
def create_order(
    product_id: int,
    quantity: int,
    destination: str,
) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this to open a new customer/internal order in pending status.
    Input: product_id, quantity (>0), destination (non-empty text).
    Output: the newly created order record; validation errors return invalid_input.
    """
    try:
        req = CreateOrderRequest(
            product_id=product_id,
            quantity=quantity,
            destination=destination,
        )
    except ValidationError as exc:
        return _handle_validation_error(exc)

    with get_connection() as conn:
        return services.create_order_service(conn, req)


@app.tool()
def update_order_status(
    order_id: int,
    status: str,
) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this to transition an existing order through lifecycle states.
    Input: order_id and status (pending|processing|shipped|delivered|cancelled).
    Output: updated order record; unknown status returns invalid_input.
    """
    with get_connection() as conn:
        return services.update_order_status_service(conn, order_id, status)


@app.tool()
def transfer_stock(
    product_id: int,
    from_warehouse_id: int,
    to_warehouse_id: int,
    quantity: int,
) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this to rebalance inventory between two different warehouses.
    Input: product_id, from_warehouse_id, to_warehouse_id, quantity (>0).
    Output: transfer summary; insufficient stock returns business_rule_violation.
    """
    try:
        req = TransferStockRequest(
            product_id=product_id,
            from_warehouse_id=from_warehouse_id,
            to_warehouse_id=to_warehouse_id,
            quantity=quantity,
        )
    except ValidationError as exc:
        return _handle_validation_error(exc)

    with get_connection() as conn:
        return services.transfer_stock_service(conn, req)


@app.tool()
def record_shipment(
    order_id: int,
    warehouse_id: int,
) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this when an order is physically shipped from a warehouse.
    Input: order_id and warehouse_id.
    Output: shipment record and current order state (may be set to shipped).
    """
    try:
        req = RecordShipmentRequest(order_id=order_id, warehouse_id=warehouse_id)
    except ValidationError as exc:
        return _handle_validation_error(exc)

    with get_connection() as conn:
        return services.record_shipment_service(conn, req)


@app.tool()
def get_warehouse_summary(
    warehouse_id: int,
) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this for dashboard/reporting metrics on a single warehouse.
    Input: warehouse_id.
    Output: warehouse info plus distinct_products, total_units, and utilization.
    """
    with get_connection() as conn:
        return services.get_warehouse_summary_service(conn, warehouse_id)


@app.tool()
def list_warehouses(
    location: Optional[str] = None,
) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this to discover warehouse IDs before inventory/transfer operations.
    Input: optional location substring filter.
    Output: warehouse list matching the filter (or all warehouses if omitted).
    """
    with get_connection() as conn:
        return services.list_warehouses_service(conn, location)


@app.tool()
def get_low_stock_report(
    warehouse_id: Optional[int] = None,
) -> EnvelopeSuccess | EnvelopeError:
    """
    Use this for replenishment planning and proactive shortage detection.
    Input: optional warehouse_id; omit to evaluate aggregate stock globally.
    Output: products where quantity is below reorder_threshold.
    """
    with get_connection() as conn:
        return services.get_low_stock_report_service(conn, warehouse_id)


def run() -> None:
    """CLI entrypoint for running the MCP server over stdio."""
    app.run(transport="stdio")
