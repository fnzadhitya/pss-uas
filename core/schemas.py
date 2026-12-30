from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from ninja import Schema


class ErrorResponseSchema(Schema):
    detail: str


class MessageResponseSchema(Schema):
    detail: str


class HealthResponseSchema(Schema):
    status: str
    service: str
    database: str
    timezone: str
    timestamp: str
    detail: Optional[str] = None


class LoginInSchema(Schema):
    username: str
    password: str


class UserOutSchema(Schema):
    id: int
    username: str
    email: str
    role: str
    is_active: bool
    created_at: datetime


class LoginOutSchema(Schema):
    access_token: str
    token_type: str = "bearer"
    user: UserOutSchema


class CategoryInSchema(Schema):
    name: str
    description: Optional[str] = None


class CategoryOutSchema(Schema):
    id: int
    name: str
    description: Optional[str] = None
    created_at: datetime


class ProductInSchema(Schema):
    category_id: int
    name: str
    price: Decimal
    stock: int = 0
    is_active: bool = True


class ProductOutSchema(Schema):
    id: int
    category_id: int
    category_name: str
    name: str
    price: Decimal
    stock: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @staticmethod
    def resolve_category_name(obj) -> str:
        if isinstance(obj, dict):
            return obj["category_name"]
        return obj.category.name


class RestockInSchema(Schema):
    quantity: int


class OrderItemInSchema(Schema):
    product_id: int
    quantity: int


class OrderCreateInSchema(Schema):
    order_type: str
    discount: Decimal = Decimal("0.00")
    items: List[OrderItemInSchema]


class OrderItemOutSchema(Schema):
    id: int
    product_id: int
    product_name: str
    quantity: int
    unit_price: Decimal
    subtotal: Decimal

    @staticmethod
    def resolve_product_name(obj) -> str:
        return obj.product.name


class PaymentOutSchema(Schema):
    id: int
    method: str
    amount_paid: Decimal
    change_amount: Decimal
    paid_at: datetime


class OrderOutSchema(Schema):
    id: int
    order_number: str
    cashier_id: int
    cashier_username: str
    order_type: str
    subtotal: Decimal
    discount: Decimal
    total: Decimal
    status: str
    void_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    items: List[OrderItemOutSchema]
    payment: Optional[PaymentOutSchema] = None

    @staticmethod
    def resolve_cashier_username(obj) -> str:
        return obj.cashier.username

    @staticmethod
    def resolve_items(obj):
        return list(obj.items.all())

    @staticmethod
    def resolve_payment(obj):
        try:
            return obj.payment
        except Exception:
            return None


class OrderPayInSchema(Schema):
    method: str
    amount_paid: Decimal


class OrderVoidInSchema(Schema):
    void_reason: str


class PaymentMethodSummarySchema(Schema):
    method: str
    transaction_count: int
    total_amount: Decimal


class TopProductSchema(Schema):
    product_id: int
    product_name: str
    total_quantity: int
    total_revenue: Decimal


class ReportSummaryOutSchema(Schema):
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    total_paid_orders: int
    total_gross_sales: Decimal
    total_discount: Decimal
    total_net_revenue: Decimal
    payment_methods: List[PaymentMethodSummarySchema]
    top_products: List[TopProductSchema]
