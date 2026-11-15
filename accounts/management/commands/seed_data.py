from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Profile
from catalog import services as catalog_services
from orders.models import Order, OrderItem


CLOTHES_PRODUCTS = [
    {"name": "Classic Cotton T-Shirt", "category": "T-Shirts", "price": 19.99, "stock": 50, "tags": ["cotton", "basic", "casual"], "sizes": ["XS","S","M","L","XL"], "colors": ["White","Black","Navy"], "description": "Soft breathable cotton tee for everyday wear."},
    {"name": "Slim Fit Jeans", "category": "Jeans", "price": 49.99, "stock": 35, "tags": ["denim", "slim", "casual"], "sizes": ["28","30","32","34","36"], "colors": ["Blue","Black"], "description": "Stretch denim jeans with a modern slim silhouette."},
    {"name": "Oversized Hoodie", "category": "Hoodies", "price": 39.99, "stock": 28, "tags": ["fleece", "streetwear", "warm"], "sizes": ["S","M","L","XL"], "colors": ["Gray","Olive","Black"], "description": "Cozy fleece hoodie with an oversized fit."},
    {"name": "Linen Summer Shirt", "category": "Shirts", "price": 34.50, "stock": 22, "tags": ["linen", "summer", "breathable"], "sizes": ["S","M","L","XL"], "colors": ["White","Beige","Sky Blue"], "description": "Lightweight linen shirt perfect for warm days."},
    {"name": "Tailored Chino Pants", "category": "Pants", "price": 44.00, "stock": 30, "tags": ["chino", "smart-casual"], "sizes": ["28","30","32","34","36"], "colors": ["Khaki","Navy","Black"], "description": "Versatile chinos that dress up or down."},
    {"name": "Athletic Joggers", "category": "Activewear", "price": 29.99, "stock": 40, "tags": ["sport", "comfort", "stretch"], "sizes": ["S","M","L","XL"], "colors": ["Black","Charcoal"], "description": "Performance joggers for workouts and lounging."},
    {"name": "Denim Jacket", "category": "Jackets", "price": 69.00, "stock": 15, "tags": ["denim", "layering", "classic"], "sizes": ["S","M","L","XL"], "colors": ["Blue","Black"], "description": "Timeless denim jacket with durable stitching."},
    {"name": "Pleated Midi Skirt", "category": "Skirts", "price": 42.00, "stock": 18, "tags": ["pleated", "elegant"], "sizes": ["XS","S","M","L"], "colors": ["Black","Blush"], "description": "Flowy pleated skirt for work or weekends."},
    {"name": "Wool Blend Coat", "category": "Coats", "price": 120.00, "stock": 10, "tags": ["wool", "winter", "formal"], "sizes": ["S","M","L"], "colors": ["Camel","Charcoal"], "description": "Warm wool-blend coat with a tailored finish."},
    {"name": "Everyday Crew Socks (3-pack)", "category": "Accessories", "price": 12.99, "stock": 80, "tags": ["cotton", "essentials"], "sizes": ["One Size"], "colors": ["White","Black","Mixed"], "description": "Comfortable crew socks for daily wear."},
    {"name": "Relaxed Fit Shorts", "category": "Shorts", "price": 24.99, "stock": 25, "tags": ["summer", "casual"], "sizes": ["S","M","L","XL"], "colors": ["Navy","Olive"], "description": "Breathable shorts with a relaxed fit."},
    {"name": "Ribbed Knit Sweater", "category": "Sweaters", "price": 54.00, "stock": 20, "tags": ["knit", "warm", "layering"], "sizes": ["S","M","L","XL"], "colors": ["Cream","Burgundy","Forest"], "description": "Soft ribbed sweater ideal for layering."},
]


class Command(BaseCommand):
    help = "Seed clothes-centric demo data (users/profiles, Mongo catalog, sample orders)."

    def add_arguments(self, parser):
        parser.add_argument("--skip-mongo", action="store_true", help="Skip seeding MongoDB products.")
        parser.add_argument("--skip-orders", action="store_true", help="Skip creating sample orders.")

    def handle(self, *args, **options):
        admin_user = self._ensure_user("admin", "admin@example.com", "adminpass123", is_superuser=True, is_staff=True, role=Profile.ROLE_ADMIN)
        alice = self._ensure_user("alice", "alice@example.com", "alicepass123", role=Profile.ROLE_CUSTOMER, first="Alice", last="Nguyen")
        bob = self._ensure_user("bob", "bob@example.com", "bobpass123", role=Profile.ROLE_CUSTOMER, first="Bob", last="Martinez")
        self._style_profile(alice.profile, gender="Female", city="Hanoi", country="Vietnam", prefs=["T-Shirts", "Jeans", "Dresses"])
        self._style_profile(bob.profile, gender="Male", city="Ho Chi Minh City", country="Vietnam", prefs=["Hoodies", "Jackets", "Activewear"])
        self.stdout.write(self.style.SUCCESS("Users/profiles ready: admin/alice/bob (demo passwords set if newly created)."))

        product_ids = []
        if not options["skip_mongo"]:
            product_ids = self._seed_products()
        else:
            self.stdout.write("Skipped MongoDB product seeding.")

        if not options["skip_orders"] and not options["skip_mongo"] and product_ids:
            self._seed_orders(alice, product_ids[:3])
            self._seed_orders(bob, product_ids[2:5])
            self.stdout.write(self.style.SUCCESS("Sample orders created."))
        elif options["skip_orders"]:
            self.stdout.write("Skipped sample orders.")

        self.stdout.write(self.style.SUCCESS("Seed complete."))

    def _ensure_user(self, username, email, password, *, is_superuser=False, is_staff=False, role=Profile.ROLE_CUSTOMER, first="", last=""):
        user, created = User.objects.get_or_create(username=username, defaults={"email": email, "is_staff": is_staff or is_superuser, "is_superuser": is_superuser, "first_name": first, "last_name": last})
        if created:
            user.set_password(password)
            user.save()
        profile, _ = Profile.objects.get_or_create(user=user)
        if profile.role != role:
            profile.role = role
            profile.save(update_fields=["role", "updated_at"])
        return user

    def _style_profile(self, profile, *, gender="", city="", country="", prefs=None):
        profile.gender = gender
        profile.city = city
        profile.country = country
        profile.preferred_categories = prefs or []
        profile.refresh_tenure(save=False)
        profile.save()

    def _seed_products(self):
        try:
            catalog_services.ensure_indexes()
            existing, _ = catalog_services.list_products(page=1, page_size=1, include_inactive=True)
        except Exception as exc:  # noqa: BLE001
            self.stderr.write(self.style.WARNING(f"MongoDB unavailable, skipping products: {exc}"))
            return []
        # Seed if catalog is empty
        try:
            _, total = catalog_services.list_products(page=1, page_size=1, include_inactive=True)
        except Exception:
            total = 0
        if total > 0:
            self.stdout.write(f"Catalog already has {total} products; skipping product inserts.")
            try:
                products, _ = catalog_services.list_products(page=1, page_size=20, include_inactive=True)
                return [p["id"] for p in products]
            except Exception:
                return []

        ids = []
        for p in CLOTHES_PRODUCTS:
            try:
                ids.append(catalog_services.create_product(dict(p, is_active=True, rating=0.0, rating_count=0)))
            except Exception as exc:  # noqa: BLE001
                self.stderr.write(self.style.WARNING(f"Failed to create {p['name']}: {exc}"))
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(ids)} clothes products into MongoDB."))
        return ids

    @transaction.atomic
    def _seed_orders(self, user, product_ids):
        try:
            products = catalog_services.get_products_by_ids(product_ids)
        except Exception:
            return
        if not products:
            return
        # avoid duplicating demo orders for same user on repeated seeds
        if user.orders.filter(status="COMPLETED").exists():
            return
        total = Decimal("0.00")
        order = Order.objects.create(user=user, status="COMPLETED", total_amount=Decimal("0.00"))
        items = []
        for p in products[:2]:
            qty = 1
            price = Decimal(str(p["price"]))
            items.append(OrderItem(order=order, product_id=p["id"], product_name=p["name"], category=p.get("category", ""), price=price, quantity=qty))
            total += price * qty
        if items:
            OrderItem.objects.bulk_create(items)
            order.total_amount = total
            order.save(update_fields=["total_amount", "updated_at"])