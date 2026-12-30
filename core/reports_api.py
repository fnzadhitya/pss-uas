from datetime import date, datetime, time
from decimal import Decimal
from typing import Optional

from django.db.models import Count, DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from ninja import Router
from ninja.errors import HttpError

from core.auth import owner_only_auth
from core.cache_utils import (
    REPORTS_VERSION_KEY,
    build_cache_key,
    cache_get_safe,
    cache_set_safe,
)
from core.models import Order, OrderItem, Payment
from core.schemas import (
    ErrorResponseSchema,
    PaymentMethodSummarySchema,
    ReportSummaryOutSchema,
    TopProductSchema,
)

router = Router(tags=["Reports"])


@router.get(
    "/summary",
    auth=owner_only_auth,
    response={
        200: ReportSummaryOutSchema,
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
    },
    summary="Ringkasan laporan penjualan",
    description="Menampilkan ringkasan transaksi paid, omzet bersih, total diskon, rekap per metode pembayaran, dan 5 produk terlaris (khusus Owner). Transaksi open & void tidak dihitung.",
)
def report_summary(
    request,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    tz = timezone.get_current_timezone()
    parsed_start = None
    parsed_end = None
    start_dt = None
    end_dt = None

    if start_date:
        try:
            parsed_start = date.fromisoformat(start_date.strip())
        except ValueError:
            raise HttpError(400, "Format start_date tidak valid. Gunakan YYYY-MM-DD.")
        start_dt = timezone.make_aware(datetime.combine(parsed_start, time.min), tz)

    if end_date:
        try:
            parsed_end = date.fromisoformat(end_date.strip())
        except ValueError:
            raise HttpError(400, "Format end_date tidak valid. Gunakan YYYY-MM-DD.")
        end_dt = timezone.make_aware(datetime.combine(parsed_end, time.max), tz)

    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise HttpError(400, "start_date tidak boleh lebih besar dari end_date.")

    cache_key = build_cache_key(
        "reports_summary",
        REPORTS_VERSION_KEY,
        parsed_start.isoformat() if parsed_start else None,
        parsed_end.isoformat() if parsed_end else None,
    )
    cached = cache_get_safe(cache_key)
    if cached is not None:
        return 200, cached

    paid_orders = Order.objects.filter(status=Order.Status.PAID)
    if start_dt:
        paid_orders = paid_orders.filter(created_at__gte=start_dt)
    if end_dt:
        paid_orders = paid_orders.filter(created_at__lte=end_dt)

    zero_decimal = Value(Decimal("0.00"), output_field=DecimalField(max_digits=12, decimal_places=2))

    agg = paid_orders.aggregate(
        total_paid_orders=Count("id"),
        total_gross_sales=Coalesce(Sum("subtotal"), zero_decimal),
        total_discount=Coalesce(Sum("discount"), zero_decimal),
        total_net_revenue=Coalesce(Sum("total"), zero_decimal),
    )

    payment_qs = Payment.objects.filter(order__in=paid_orders)
    payment_rows = (
        payment_qs.values("method")
        .annotate(
            transaction_count=Count("id"),
            total_amount=Coalesce(Sum("order__total"), zero_decimal),
        )
        .order_by("method")
    )
    payment_methods = [
        PaymentMethodSummarySchema(
            method=row["method"],
            transaction_count=row["transaction_count"],
            total_amount=row["total_amount"],
        )
        for row in payment_rows
    ]

    top_product_rows = (
        OrderItem.objects.filter(order__in=paid_orders)
        .values("product_id", "product__name")
        .annotate(
            total_quantity=Sum("quantity"),
            total_revenue=Coalesce(Sum("subtotal"), zero_decimal),
        )
        .order_by("-total_quantity", "-total_revenue")[:5]
    )
    top_products = [
        TopProductSchema(
            product_id=row["product_id"],
            product_name=row["product__name"],
            total_quantity=row["total_quantity"],
            total_revenue=row["total_revenue"],
        )
        for row in top_product_rows
    ]

    summary = ReportSummaryOutSchema(
        start_date=parsed_start.isoformat() if parsed_start else None,
        end_date=parsed_end.isoformat() if parsed_end else None,
        total_paid_orders=agg["total_paid_orders"],
        total_gross_sales=agg["total_gross_sales"],
        total_discount=agg["total_discount"],
        total_net_revenue=agg["total_net_revenue"],
        payment_methods=payment_methods,
        top_products=top_products,
    )
    cache_set_safe(cache_key, summary.model_dump())
    return 200, summary
