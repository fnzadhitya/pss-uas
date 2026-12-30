from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.cache_utils import invalidate_products_cache, invalidate_reports_cache
from core.models import Category, Order, OrderItem, Payment, Product, User


class Command(BaseCommand):
    help = "Seed data demo Djayaraya Coffee POS secara idempoten (aman dijalankan berulang kali)."

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write("Memulai seeding data demo Djayaraya Coffee POS...")

        # 1. Demo Users (Owner & Kasir)
        owner, owner_created = User.objects.get_or_create(
            username="owner",
            defaults={
                "email": "owner@djayaraya.coffee",
                "first_name": "Owner",
                "last_name": "Djayaraya",
                "role": User.Role.OWNER,
                "is_staff": True,
                "is_superuser": True,
                "is_active": True,
            },
        )
        if owner_created:
            owner.set_password("owner123")
            owner.save()

        kasir, kasir_created = User.objects.get_or_create(
            username="kasir",
            defaults={
                "email": "kasir@djayaraya.coffee",
                "first_name": "Kasir",
                "last_name": "Djayaraya",
                "role": User.Role.KASIR,
                "is_staff": False,
                "is_superuser": False,
                "is_active": True,
            },
        )
        if kasir_created:
            kasir.set_password("kasir123")
            kasir.save()

        # 2. Categories (3 kategori)
        categories_data = [
            ("Coffee", "Aneka minuman kopi espresso-based dan signature coffee"),
            ("Non-Coffee", "Minuman teh, matcha, dan cokelat tanpa kopi"),
            ("Pastry", "Roti dan camilan pendamping kopi fresh from the oven"),
        ]
        categories = {}
        for name, desc in categories_data:
            cat, _ = Category.objects.get_or_create(
                name=name,
                defaults={"description": desc},
            )
            categories[name] = cat

        # 3. Products (12 produk realistis)
        products_data = [
            ("Coffee", "Espresso", Decimal("18000.00"), 50),
            ("Coffee", "Americano", Decimal("22000.00"), 45),
            ("Coffee", "Caffe Latte", Decimal("28000.00"), 40),
            ("Coffee", "Cappuccino", Decimal("28000.00"), 35),
            ("Coffee", "Kopi Susu Gula Aren", Decimal("25000.00"), 60),
            ("Coffee", "Caramel Macchiato", Decimal("32000.00"), 30),
            ("Non-Coffee", "Matcha Latte", Decimal("30000.00"), 35),
            ("Non-Coffee", "Chocolate Signature", Decimal("27000.00"), 30),
            ("Non-Coffee", "Lychee Tea", Decimal("22000.00"), 40),
            ("Pastry", "Butter Croissant", Decimal("24000.00"), 25),
            ("Pastry", "Pain au Chocolat", Decimal("26000.00"), 20),
            ("Pastry", "Cinnamon Roll", Decimal("25000.00"), 20),
        ]
        products = {}
        for cat_name, prod_name, price, stock in products_data:
            prod, _ = Product.objects.get_or_create(
                name=prod_name,
                defaults={
                    "category": categories[cat_name],
                    "price": price,
                    "stock": stock,
                    "is_active": True,
                },
            )
            products[prod_name] = prod

        # 4. Demo Orders (4 transaksi: 2 paid, 1 open, 1 void) - idempoten via order_number
        now = timezone.now()

        # Order 1: PAID (Cash)
        if not Order.objects.filter(order_number="ORD-DEMO-0001").exists():
            p_ksga = products["Kopi Susu Gula Aren"]
            p_croissant = products["Butter Croissant"]
            subtotal = p_ksga.price * 2 + p_croissant.price * 1
            discount = Decimal("5000.00")
            total = subtotal - discount

            o1 = Order.objects.create(
                cashier=kasir,
                order_number="ORD-DEMO-0001",
                order_type=Order.OrderType.DINE_IN,
                subtotal=subtotal,
                discount=discount,
                total=total,
                status=Order.Status.PAID,
            )
            OrderItem.objects.bulk_create(
                [
                    OrderItem(
                        order=o1,
                        product=p_ksga,
                        quantity=2,
                        unit_price=p_ksga.price,
                        subtotal=p_ksga.price * 2,
                    ),
                    OrderItem(
                        order=o1,
                        product=p_croissant,
                        quantity=1,
                        unit_price=p_croissant.price,
                        subtotal=p_croissant.price,
                    ),
                ]
            )
            Payment.objects.create(
                order=o1,
                method=Payment.Method.CASH,
                amount_paid=Decimal("100000.00"),
                change_amount=Decimal("100000.00") - total,
                paid_at=now,
            )

        # Order 2: PAID (QRIS)
        if not Order.objects.filter(order_number="ORD-DEMO-0002").exists():
            p_latte = products["Caffe Latte"]
            p_matcha = products["Matcha Latte"]
            subtotal = p_latte.price * 1 + p_matcha.price * 2
            discount = Decimal("0.00")
            total = subtotal - discount

            o2 = Order.objects.create(
                cashier=kasir,
                order_number="ORD-DEMO-0002",
                order_type=Order.OrderType.TAKE_AWAY,
                subtotal=subtotal,
                discount=discount,
                total=total,
                status=Order.Status.PAID,
            )
            OrderItem.objects.bulk_create(
                [
                    OrderItem(
                        order=o2,
                        product=p_latte,
                        quantity=1,
                        unit_price=p_latte.price,
                        subtotal=p_latte.price,
                    ),
                    OrderItem(
                        order=o2,
                        product=p_matcha,
                        quantity=2,
                        unit_price=p_matcha.price,
                        subtotal=p_matcha.price * 2,
                    ),
                ]
            )
            Payment.objects.create(
                order=o2,
                method=Payment.Method.QRIS,
                amount_paid=total,
                change_amount=Decimal("0.00"),
                paid_at=now,
            )

        # Order 3: OPEN (belum dibayar)
        if not Order.objects.filter(order_number="ORD-DEMO-0003").exists():
            p_americano = products["Americano"]
            p_cinnamon = products["Cinnamon Roll"]
            subtotal = p_americano.price * 1 + p_cinnamon.price * 1
            o3 = Order.objects.create(
                cashier=kasir,
                order_number="ORD-DEMO-0003",
                order_type=Order.OrderType.DINE_IN,
                subtotal=subtotal,
                discount=Decimal("0.00"),
                total=subtotal,
                status=Order.Status.OPEN,
            )
            OrderItem.objects.bulk_create(
                [
                    OrderItem(
                        order=o3,
                        product=p_americano,
                        quantity=1,
                        unit_price=p_americano.price,
                        subtotal=p_americano.price,
                    ),
                    OrderItem(
                        order=o3,
                        product=p_cinnamon,
                        quantity=1,
                        unit_price=p_cinnamon.price,
                        subtotal=p_cinnamon.price,
                    ),
                ]
            )

        # Order 4: VOID (dibatalkan oleh owner)
        if not Order.objects.filter(order_number="ORD-DEMO-0004").exists():
            p_caramel = products["Caramel Macchiato"]
            subtotal = p_caramel.price * 1
            o4 = Order.objects.create(
                cashier=owner,
                order_number="ORD-DEMO-0004",
                order_type=Order.OrderType.TAKE_AWAY,
                subtotal=subtotal,
                discount=Decimal("0.00"),
                total=subtotal,
                status=Order.Status.VOID,
                void_reason="Pelanggan mengganti pesanan sebelum pembayaran selesai",
            )
            OrderItem.objects.create(
                order=o4,
                product=p_caramel,
                quantity=1,
                unit_price=p_caramel.price,
                subtotal=p_caramel.price,
            )

        invalidate_products_cache()
        invalidate_reports_cache()

        self.stdout.write(
            self.style.SUCCESS(
                "Seeding selesai! Users: owner/owner123, kasir/kasir123 | "
                f"Categories: {Category.objects.count()} | "
                f"Products: {Product.objects.count()} | "
                f"Orders: {Order.objects.count()}"
            )
        )
