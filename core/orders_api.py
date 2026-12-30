from collections import OrderedDict
from datetime import date, datetime, time
from decimal import Decimal
from typing import List, Optional

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from ninja import Router
from ninja.errors import HttpError

from core.auth import owner_only_auth, staff_auth
from core.cache_utils import invalidate_products_cache, invalidate_reports_cache
from core.models import Order, OrderItem, Payment, Product
from core.schemas import (
    ErrorResponseSchema,
    OrderCreateInSchema,
    OrderOutSchema,
    OrderPayInSchema,
    OrderVoidInSchema,
)

router = Router(tags=["Orders"])


def _parse_date_range(start_date: Optional[str], end_date: Optional[str]):
    tz = timezone.get_current_timezone()
    start_dt = None
    end_dt = None
    parsed_start = None
    parsed_end = None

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

    return start_dt, end_dt


def _generate_order_number() -> str:
    now_local = timezone.localtime(timezone.now())
    prefix = f"ORD-{now_local.strftime('%Y%m%d')}-"
    last_order = (
        Order.objects.select_for_update()
        .filter(order_number__startswith=prefix)
        .order_by("-order_number")
        .first()
    )
    if last_order:
        try:
            last_seq = int(last_order.order_number.rsplit("-", 1)[-1])
        except ValueError:
            last_seq = 0
        next_seq = last_seq + 1
    else:
        next_seq = 1
    return f"{prefix}{next_seq:04d}"


def _get_order_queryset():
    return Order.objects.select_related("cashier", "payment").prefetch_related(
        "items__product"
    )


@router.get(
    "",
    auth=staff_auth,
    response={
        200: List[OrderOutSchema],
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
    },
    summary="Riwayat pesanan",
    description="Menampilkan daftar pesanan dengan filter opsional ?status=, ?order_type=, ?search=, ?start_date=, ?end_date=.",
)
def list_orders(
    request,
    status: Optional[str] = None,
    order_type: Optional[str] = None,
    search: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    qs = _get_order_queryset()

    if status:
        valid_statuses = {choice[0] for choice in Order.Status.choices}
        if status not in valid_statuses:
            raise HttpError(400, "Filter status tidak valid. Gunakan: open, paid, atau void.")
        qs = qs.filter(status=status)

    if order_type:
        valid_types = {choice[0] for choice in Order.OrderType.choices}
        if order_type not in valid_types:
            raise HttpError(400, "Filter order_type tidak valid. Gunakan: dine_in atau take_away.")
        qs = qs.filter(order_type=order_type)

    if search:
        term = search.strip()
        qs = qs.filter(
            Q(order_number__icontains=term) | Q(cashier__username__icontains=term)
        )

    start_dt, end_dt = _parse_date_range(start_date, end_date)
    if start_dt:
        qs = qs.filter(created_at__gte=start_dt)
    if end_dt:
        qs = qs.filter(created_at__lte=end_dt)

    return list(qs)


@router.get(
    "/{order_id}",
    auth=staff_auth,
    response={
        200: OrderOutSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
    },
    summary="Detail pesanan",
    description="Menampilkan detail pesanan beserta daftar items dan data payment.",
)
def get_order(request, order_id: int):
    order = _get_order_queryset().filter(id=order_id).first()
    if not order:
        raise HttpError(404, "Pesanan tidak ditemukan.")
    return order


@router.post(
    "",
    auth=staff_auth,
    response={
        201: OrderOutSchema,
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
    },
    summary="Buat pesanan baru",
    description="Membuat pesanan baru dengan status awal open. Memvalidasi stok produk dan diskon dalam transaksi atomic.",
)
def create_order(request, payload: OrderCreateInSchema):
    valid_types = {choice[0] for choice in Order.OrderType.choices}
    if payload.order_type not in valid_types:
        raise HttpError(400, "order_type tidak valid. Gunakan 'dine_in' atau 'take_away'.")

    if not payload.items:
        raise HttpError(400, "Daftar item pesanan tidak boleh kosong.")

    if payload.discount < Decimal("0.00"):
        raise HttpError(400, "Diskon tidak boleh bernilai negatif.")

    # Gabungkan quantity untuk product_id yang sama agar validasi stok akurat
    merged_items: OrderedDict[int, int] = OrderedDict()
    for item in payload.items:
        if item.quantity <= 0:
            raise HttpError(400, "Quantity setiap item harus lebih dari 0.")
        merged_items[item.product_id] = merged_items.get(item.product_id, 0) + item.quantity

    with transaction.atomic():
        product_ids = sorted(merged_items.keys())
        products = {
            p.id: p
            for p in Product.objects.select_for_update().filter(id__in=product_ids)
        }

        subtotal = Decimal("0.00")
        order_items_to_create = []

        for product_id, qty in merged_items.items():
            product = products.get(product_id)
            if not product:
                raise HttpError(404, f"Produk dengan ID {product_id} tidak ditemukan.")
            if not product.is_active:
                raise HttpError(400, f"Produk '{product.name}' sedang tidak aktif.")
            if qty > product.stock:
                raise HttpError(
                    400,
                    f"Stok produk '{product.name}' tidak mencukupi. Tersisa {product.stock}, diminta {qty}.",
                )

            item_subtotal = product.price * qty
            subtotal += item_subtotal
            order_items_to_create.append(
                OrderItem(
                    product=product,
                    quantity=qty,
                    unit_price=product.price,
                    subtotal=item_subtotal,
                )
            )

        if payload.discount > subtotal:
            raise HttpError(
                400,
                f"Diskon ({payload.discount}) tidak boleh melebihi subtotal ({subtotal}).",
            )

        total = subtotal - payload.discount
        order = Order.objects.create(
            cashier=request.auth,
            order_number=_generate_order_number(),
            order_type=payload.order_type,
            subtotal=subtotal,
            discount=payload.discount,
            total=total,
            status=Order.Status.OPEN,
        )

        for oi in order_items_to_create:
            oi.order = order
        OrderItem.objects.bulk_create(order_items_to_create)

    order = _get_order_queryset().get(id=order.id)
    return 201, order


@router.post(
    "/{order_id}/pay",
    auth=staff_auth,
    response={
        200: OrderOutSchema,
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
        409: ErrorResponseSchema,
    },
    summary="Bayar pesanan",
    description="Memproses pembayaran pesanan berstatus open, mengurangi stok produk, dan mengubah status menjadi paid dalam transaksi atomic.",
)
def pay_order(request, order_id: int, payload: OrderPayInSchema):
    valid_methods = {choice[0] for choice in Payment.Method.choices}
    if payload.method not in valid_methods:
        raise HttpError(400, "Metode pembayaran tidak valid. Gunakan 'cash' atau 'qris'.")

    with transaction.atomic():
        order = Order.objects.select_for_update().filter(id=order_id).first()
        if not order:
            raise HttpError(404, "Pesanan tidak ditemukan.")

        if order.status == Order.Status.PAID:
            raise HttpError(409, "Pesanan ini sudah dibayar.")
        if order.status == Order.Status.VOID:
            raise HttpError(409, "Pesanan yang sudah dibatalkan (void) tidak dapat dibayar.")
        if Payment.objects.filter(order=order).exists():
            raise HttpError(409, "Pembayaran untuk pesanan ini sudah tercatat.")

        if payload.method == Payment.Method.CASH:
            if payload.amount_paid < order.total:
                raise HttpError(
                    400,
                    f"Jumlah pembayaran tunai ({payload.amount_paid}) kurang dari total tagihan ({order.total}).",
                )
            change_amount = payload.amount_paid - order.total
        else:
            if payload.amount_paid != order.total:
                raise HttpError(
                    400,
                    f"Pembayaran QRIS harus pas sebesar total tagihan ({order.total}).",
                )
            change_amount = Decimal("0.00")

        items = list(order.items.select_related("product").all())
        qty_by_product = {}
        for item in items:
            qty_by_product[item.product_id] = qty_by_product.get(item.product_id, 0) + item.quantity

        product_ids = sorted(qty_by_product.keys())
        products = {
            p.id: p
            for p in Product.objects.select_for_update().filter(id__in=product_ids)
        }

        for product_id, qty in qty_by_product.items():
            product = products[product_id]
            if qty > product.stock:
                raise HttpError(
                    400,
                    f"Stok produk '{product.name}' tidak mencukupi. Tersisa {product.stock}, diminta {qty}.",
                )

        for product_id, qty in qty_by_product.items():
            product = products[product_id]
            product.stock -= qty
            product.save(update_fields=["stock", "updated_at"])

        Payment.objects.create(
            order=order,
            method=payload.method,
            amount_paid=payload.amount_paid,
            change_amount=change_amount,
            paid_at=timezone.now(),
        )

        order.status = Order.Status.PAID
        order.save(update_fields=["status", "updated_at"])

    invalidate_products_cache()
    invalidate_reports_cache()
    order = _get_order_queryset().get(id=order_id)
    return 200, order


@router.post(
    "/{order_id}/void",
    auth=owner_only_auth,
    response={
        200: OrderOutSchema,
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
        409: ErrorResponseSchema,
    },
    summary="Batalkan (void) pesanan",
    description="Membatalkan pesanan (khusus Owner) dengan alasan wajib. Jika sebelumnya paid, stok produk dikembalikan dalam transaksi atomic.",
)
def void_order(request, order_id: int, payload: OrderVoidInSchema):
    reason = payload.void_reason.strip()
    if not reason:
        raise HttpError(400, "Alasan pembatalan (void_reason) wajib diisi.")

    with transaction.atomic():
        order = Order.objects.select_for_update().filter(id=order_id).first()
        if not order:
            raise HttpError(404, "Pesanan tidak ditemukan.")

        if order.status == Order.Status.VOID:
            raise HttpError(409, "Pesanan ini sudah dibatalkan sebelumnya.")

        was_paid = order.status == Order.Status.PAID

        if was_paid:
            items = list(order.items.all())
            qty_by_product = {}
            for item in items:
                qty_by_product[item.product_id] = (
                    qty_by_product.get(item.product_id, 0) + item.quantity
                )

            product_ids = sorted(qty_by_product.keys())
            products = {
                p.id: p
                for p in Product.objects.select_for_update().filter(id__in=product_ids)
            }
            for product_id, qty in qty_by_product.items():
                product = products[product_id]
                product.stock += qty
                product.save(update_fields=["stock", "updated_at"])

        order.status = Order.Status.VOID
        order.void_reason = reason
        order.save(update_fields=["status", "void_reason", "updated_at"])

    if was_paid:
        invalidate_products_cache()
    invalidate_reports_cache()
    order = _get_order_queryset().get(id=order_id)
    return 200, order
