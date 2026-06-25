from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class SearchProductsRequest(BaseModel):
    category: Optional[str] = Field(
        default=None,
        description="Filter by product category (electronics, clothing, food, furniture, tools).",
    )
    keyword: Optional[str] = Field(
        default=None,
        description="Case-insensitive search term applied to product name and SKU.",
    )
    below_reorder_threshold: Optional[bool] = Field(
        default=None,
        description="When true, only products whose total inventory is below their reorder threshold.",
    )


class CreateOrderRequest(BaseModel):
    product_id: int
    quantity: int
    destination: str


class TransferStockRequest(BaseModel):
    product_id: int
    from_warehouse_id: int
    to_warehouse_id: int
    quantity: int


class RecordShipmentRequest(BaseModel):
    order_id: int
    warehouse_id: int
