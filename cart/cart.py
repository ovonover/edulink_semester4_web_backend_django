"""Session-backed shopping cart. Prices are always re-read from the catalog, never trusted from the session."""

from decimal import Decimal

from catalog import services

CART_SESSION_KEY = "cart"
MAX_QUANTITY_PER_ITEM = 10


class Cart:
    def __init__(self, request):
        self.session = request.session
        self.data = self.session.get(CART_SESSION_KEY) or {}

    @staticmethod
    def make_key(product_id, size=""):
        return f"{product_id}|{size or ''}"

    def _save(self):
        self.session[CART_SESSION_KEY] = self.data
        self.session.modified = True

    def add(self, product, quantity=1, size="", replace=False):
        """Add ``quantity`` of ``product``; returns the resulting quantity (capped by stock)."""
        key = self.make_key(product["id"], size)
        current = 0 if replace else self.data.get(key, {}).get("quantity", 0)
        limit = min(MAX_QUANTITY_PER_ITEM, product["stock"])
        new_quantity = max(min(current + quantity, limit), 0)
        if new_quantity == 0:
            self.data.pop(key, None)
        else:
            self.data[key] = {"product_id": product["id"], "size": size or "", "quantity": new_quantity}
        self._save()
        return new_quantity

    def remove(self, key):
        if self.data.pop(key, None) is not None:
            self._save()
            return True
        return False

    def clear(self):
        self.data = {}
        self.session.pop(CART_SESSION_KEY, None)
        self.session.modified = True

    def __len__(self):
        return sum(item["quantity"] for item in self.data.values())

    def is_empty(self):
        return not self.data

    def lines(self):
        """
        Resolve cart contents against the live catalog.
        Returns (lines, total). Products that no longer exist are dropped.
        """
        product_ids = list({item["product_id"] for item in self.data.values()})
        products = {p["id"]: p for p in services.get_products_by_ids(product_ids)}
        lines, total, changed = [], Decimal("0.00"), False
        for key, item in list(self.data.items()):
            product = products.get(item["product_id"])
            if product is None:
                self.data.pop(key)
                changed = True
                continue
            subtotal = product["price"] * item["quantity"]
            total += subtotal
            lines.append({
                "key": key,
                "product": product,
                "size": item["size"],
                "quantity": item["quantity"],
                "subtotal": subtotal,
                "exceeds_stock": item["quantity"] > product["stock"],
            })
        if changed:
            self._save()
        return lines, total
