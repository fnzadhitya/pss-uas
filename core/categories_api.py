from typing import List, Optional

from django.db.models.deletion import ProtectedError
from ninja import Router
from ninja.errors import HttpError

from core.auth import owner_only_auth, staff_auth
from core.cache_utils import invalidate_products_cache
from core.models import Category
from core.schemas import (
    CategoryInSchema,
    CategoryOutSchema,
    ErrorResponseSchema,
    MessageResponseSchema,
)

router = Router(tags=["Categories"])


@router.get(
    "",
    auth=staff_auth,
    response={200: List[CategoryOutSchema], 401: ErrorResponseSchema, 403: ErrorResponseSchema},
    summary="Daftar kategori",
    description="Menampilkan daftar kategori produk. Mendukung pencarian opsional dengan ?search=.",
)
def list_categories(request, search: Optional[str] = None):
    qs = Category.objects.all()
    if search:
        qs = qs.filter(name__icontains=search.strip())
    return list(qs)


@router.post(
    "",
    auth=owner_only_auth,
    response={
        201: CategoryOutSchema,
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        409: ErrorResponseSchema,
    },
    summary="Tambah kategori",
    description="Menambahkan kategori baru (khusus Owner).",
)
def create_category(request, payload: CategoryInSchema):
    name = payload.name.strip()
    if not name:
        raise HttpError(400, "Nama kategori tidak boleh kosong.")

    if Category.objects.filter(name__iexact=name).exists():
        raise HttpError(409, f"Kategori dengan nama '{name}' sudah ada.")

    category = Category.objects.create(
        name=name,
        description=payload.description.strip() if payload.description else None,
    )
    return 201, category


@router.put(
    "/{category_id}",
    auth=owner_only_auth,
    response={
        200: CategoryOutSchema,
        400: ErrorResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
        409: ErrorResponseSchema,
    },
    summary="Ubah kategori",
    description="Mengubah data kategori berdasarkan ID (khusus Owner).",
)
def update_category(request, category_id: int, payload: CategoryInSchema):
    category = Category.objects.filter(id=category_id).first()
    if not category:
        raise HttpError(404, "Kategori tidak ditemukan.")

    name = payload.name.strip()
    if not name:
        raise HttpError(400, "Nama kategori tidak boleh kosong.")

    if Category.objects.filter(name__iexact=name).exclude(id=category_id).exists():
        raise HttpError(409, f"Kategori dengan nama '{name}' sudah ada.")

    category.name = name
    category.description = payload.description.strip() if payload.description else None
    category.save(update_fields=["name", "description"])
    invalidate_products_cache()
    return 200, category


@router.delete(
    "/{category_id}",
    auth=owner_only_auth,
    response={
        200: MessageResponseSchema,
        401: ErrorResponseSchema,
        403: ErrorResponseSchema,
        404: ErrorResponseSchema,
        409: ErrorResponseSchema,
    },
    summary="Hapus kategori",
    description="Menghapus kategori jika tidak memiliki produk terkait (khusus Owner).",
)
def delete_category(request, category_id: int):
    category = Category.objects.filter(id=category_id).first()
    if not category:
        raise HttpError(404, "Kategori tidak ditemukan.")

    if category.products.exists():
        raise HttpError(
            409,
            "Kategori tidak dapat dihapus karena masih memiliki produk terkait.",
        )

    try:
        category.delete()
    except ProtectedError:
        raise HttpError(
            409,
            "Kategori tidak dapat dihapus karena masih memiliki produk terkait.",
        )

    invalidate_products_cache()
    return 200, MessageResponseSchema(detail="Kategori berhasil dihapus.")
