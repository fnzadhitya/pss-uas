from decimal import Decimal
from typing import List, Optional

from django.db import transaction
from django.db.models.deletion import ProtectedError
from ninja import Router
from ninja.errors import HttpError

from core.auth import owner_only_auth, staff_auth
from core.cache_utils import (
    PRODUCTS_VERSION_KEY,
    build_cache_key,
    cache_get_safe,
    cache_set_safe,
    invalidate_products_cache,
)
from core.models import Category, Product
from core.schemas import (
    ErrorResponseSchema,
    MessageResponseSchema,
    ProductInSchema,
    ProductOutSchema,
    RestockInSchema,
)

router = Router(tags=["Products"])


@router.get(
    "",
    auth=staff_auth,
    response={200: List[ProductOutSchema], 401: ErrorResponseSchema, 403: ErrorResponseSchema},
    summary="Daftar produk",
    description="Menampilkan daftar produk. Mendukung filter ?search=, ?category_id=, dan ?is_active=.",
)
def list_products(
    request,
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    is_active: Optional[bool] = None,
):
    search_norm = search.strip().lower() if search else None
    cache_key = build_cache_key(
        "products",
        PRODUCTS_VERSION_KEY,
        search_norm,
        category_id,
        is_active,
    )
    cached = cache_get_safe(cache_key)
    if cached is not None:
        return cached

    qs = Product.objects.select_related("category").all()
    if search_norm:
        qs = qs.filter(name__icontains=search_norm)
    if category_id is not None:
        qs = qs.filter(category_id=category_id)
    if is_active is not None:
        qs = qs.filter(is_active=is_active)

    result = [ProductOutSchema.from_orm(p).model_dump() for p in qs]
    cache_set_safe(cache_key, result)
    return result


@router.get(
    "/{product_id}",
    auth=staff_auth,
    response={
        200: ProductOutSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
    },
    summary="Detail produk",
    description="Menampilkan detail satu produk berdasarkan ID.",
)
def get_product(request, product_id: int):
    product = Product.objects.select_related("category").filter(id=product_id).first()
    if not product:
        raise HttpError(404, "Produk tidak ditemukan.")
    return product


@router.post(
    "",
    auth=owner_only_auth,
    response={
        201: ProductOutSchema,
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
    },
    summary="Tambah produk",
    description="Menambahkan produk baru (khusus Owner).",
)
def create_product(request, payload: ProductInSchema):
    name = payload.name.strip()
    if not name:
        raise HttpError(400, "Nama produk tidak boleh kosong.")
    if payload.price < Decimal("0.00"):
        raise HttpError(400, "Harga produk tidak boleh negatif.")
    if payload.stock < 0:
        raise HttpError(400, "Stok produk tidak boleh negatif.")

    category = Category.objects.filter(id=payload.category_id).first()
    if not category:
        raise HttpError(404, "Kategori tidak ditemukan.")

    product = Product.objects.create(
        category=category,
        name=name,
        price=payload.price,
        stock=payload.stock,
        is_active=payload.is_active,
    )
    invalidate_products_cache()
    return 201, product


@router.put(
    "/{product_id}",
    auth=owner_only_auth,
    response={
        200: ProductOutSchema,
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
    },
    summary="Ubah produk",
    description="Mengubah data produk berdasarkan ID (khusus Owner).",
)
def update_product(request, product_id: int, payload: ProductInSchema):
    product = Product.objects.select_related("category").filter(id=product_id).first()
    if not product:
        raise HttpError(404, "Produk tidak ditemukan.")

    name = payload.name.strip()
    if not name:
        raise HttpError(400, "Nama produk tidak boleh kosong.")
    if payload.price < Decimal("0.00"):
        raise HttpError(400, "Harga produk tidak boleh negatif.")
    if payload.stock < 0:
        raise HttpError(400, "Stok produk tidak boleh negatif.")

    category = Category.objects.filter(id=payload.category_id).first()
    if not category:
        raise HttpError(404, "Kategori tidak ditemukan.")

    product.category = category
    product.name = name
    product.price = payload.price
    product.stock = payload.stock
    product.is_active = payload.is_active
    product.save(update_fields=["category", "name", "price", "stock", "is_active", "updated_at"])
    invalidate_products_cache()
    return 200, product


@router.patch(
    "/{product_id}/restock",
    auth=owner_only_auth,
    response={
        200: ProductOutSchema,
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
    },
    summary="Restock produk",
    description="Menambah stok produk dengan quantity > 0 (khusus Owner).",
)
def restock_product(request, product_id: int, payload: RestockInSchema):
    if payload.quantity <= 0:
        raise HttpError(400, "Quantity restock harus lebih dari 0.")

    with transaction.atomic():
        product = (
            Product.objects.select_for_update()
            .select_related("category")
            .filter(id=product_id)
            .first()
        )
        if not product:
            raise HttpError(404, "Produk tidak ditemukan.")

        product.stock += payload.quantity
        product.save(update_fields=["stock", "updated_at"])

    invalidate_products_cache()
    return 200, product


@router.delete(
    "/{product_id}",
    auth=owner_only_auth,
    response={
        200: MessageResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
        409: ErrorResponseSchema,
    },
    summary="Hapus produk",
    description="Menghapus produk jika belum pernah masuk ke order_items (khusus Owner).",
)
def delete_product(request, product_id: int):
    product = Product.objects.filter(id=product_id).first()
    if not product:
        raise HttpError(404, "Produk tidak ditemukan.")

    if product.order_items.exists():
        raise HttpError(
            409,
            "Produk tidak dapat dihapus karena sudah pernah digunakan dalam transaksi pesanan.",
        )

    try:
        product.delete()
    except ProtectedError:
        raise HttpError(
            409,
            "Produk tidak dapat dihapus karena sudah pernah digunakan dalam transaksi pesanan.",
        )

    invalidate_products_cache()
    return 200, MessageResponseSchema(detail="Produk berhasil dihapus.")
