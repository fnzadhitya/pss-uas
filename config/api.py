from ninja import NinjaAPI

from core.api import router as system_router
from core.auth_api import router as auth_router
from core.categories_api import router as categories_router
from core.orders_api import router as orders_router
from core.products_api import router as products_router
from core.reports_api import router as reports_router

api = NinjaAPI(
    title="Djayaraya Coffee POS API",
    version="1.0.0",
    description="REST API backend untuk sistem kasir (Point of Sale) UMKM Coffee Shop Djayaraya Coffee.",
    docs_url="/docs",
)

api.add_router("", system_router)
api.add_router("/auth", auth_router)
api.add_router("/categories", categories_router)
api.add_router("/products", products_router)
api.add_router("/orders", orders_router)
api.add_router("/reports", reports_router)
