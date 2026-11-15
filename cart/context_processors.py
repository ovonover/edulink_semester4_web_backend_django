from .cart import Cart


def cart(request):
    """Expose the number of items in the cart to every template (navbar badge)."""
    if not hasattr(request, "session"):
        return {"cart_count": 0}
    return {"cart_count": len(Cart(request))}
