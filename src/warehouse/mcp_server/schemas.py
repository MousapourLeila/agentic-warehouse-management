from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class EnvelopeSuccess(BaseModel):
    ok: bool = True
    data: object


class EnvelopeErrorDetail(BaseModel):
    type: str
    message: str
    details: Optional[dict] = None


class EnvelopeError(BaseModel):
    ok: bool = False
    error: EnvelopeErrorDetail


def success(data: object) -> EnvelopeSuccess:
    return EnvelopeSuccess(data=data)


def error(kind: str, message: str, details: Optional[dict] = None) -> EnvelopeError:
    return EnvelopeError(error=EnvelopeErrorDetail(type=kind, message=message, details=details))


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


class ProductSummary(BaseModel):
    id: int
    name: str
    sku: str
    category: str
    unit_price: float
    reorder_threshold: int
    total_quantity: int


class InventoryEntry(BaseModel):
    product_id: int
    product_name: str
    sku: str
    category: str
    quantity: int
    reorder_threshold: int
    last_restocked_at: Optional[str] = None
    updated_at: str


class WarehouseSummary(BaseModel):
    id: int
    name: str
    location: str
    capacity: int
    created_at: str


class ProductDetail(BaseModel):
    id: int
    name: str
    sku: str
    category: str
    unit_price: float
    reorder_threshold: int
    created_at: str


class ProductInventoryByWarehouse(BaseModel):
    warehouse_id: int
    warehouse_name: str
    location: str
    quantity: int
    last_restocked_at: Optional[str] = None
    updated_at: str


class GetProductDetailsResponse(BaseModel):
    product: ProductDetail
    inventory_by_warehouse: List[ProductInventoryByWarehouse]


class CreateOrderRequest(BaseModel):
    product_id: int
    quantity: int
    destination: str


class OrderDto(BaseModel):
    id: int
    product_id: int
    quantity: int
    status: str
    destination: str
    created_at: str
    updated_at: str


class TransferStockRequest(BaseModel):
    product_id: int
    from_warehouse_id: int
    to_warehouse_id: int
    quantity: int


class RecordShipmentRequest(BaseModel):
    order_id: int
    warehouse_id: int


class WarehouseStats(BaseModel):
    warehouse: WarehouseSummary
    distinct_products: int
    total_units: int
    utilization: float


class LowStockEntry(BaseModel):
    product_id: int
    name: str
    sku: str
    category: str
    reorder_threshold: int
    total_quantity: int

