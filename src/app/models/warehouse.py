from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel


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


class OrderDto(BaseModel):
    id: int
    product_id: int
    quantity: int
    status: str
    destination: str
    created_at: str
    updated_at: str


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
