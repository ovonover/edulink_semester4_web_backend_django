from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from catalog import services
from catalog.recommendations import recommended_for_user
from catalog.services import CatalogUnavailable

from .cart import Cart


def _parse_quantity(value, default=1):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_next(request, fallback="cart:detail"):
    nxt = request.POST.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect(fallback)


def cart_detail(request):
    cart = Cart(request)
    try:
        lines, total = cart.lines()
        in_cart = [line["product"]["id"] for line in lines]
        suggestions, _ = recommended_for_user(request.user, k=4, exclude_ids=in_cart)
    except CatalogUnavailable:
        return render(request, "cart/cart_detail.html", {
            "catalog_error": "The product catalog is temporarily unavailable.",
        }, status=503)
    return render(request, "cart/cart_detail.html", {
        "lines": lines,
        "total": total,
        "suggestions": suggestions,
    })


@require_POST
def cart_add(request, product_id):
    quantity = max(_parse_quantity(request.POST.get("quantity")), 1)
    size = request.POST.get("size", "").strip()
    try:
        product = services.get_product(product_id)
    except CatalogUnavailable:
        messages.error(request, "The catalog is unavailable right now. Please try again.")
        return _safe_next(request)
    if product is None:
        messages.error(request, "That product is no longer available.")
        return redirect("catalog:product_list")
    if product["sizes"] and size not in product["sizes"]:
        messages.error(request, "Please choose a size.")
        return redirect("catalog:product_detail", product_id=product_id)
    if not product["in_stock"]:
        messages.error(request, f"{product['name']} is out of stock.")
        return _safe_next(request)

    cart = Cart(request)
    before = cart.data.get(Cart.make_key(product_id, size), {}).get("quantity", 0)
    new_quantity = cart.add(product, quantity=quantity, size=size)
    if new_quantity - before < quantity:
        messages.warning(request, f"Only {new_quantity} of {product['name']} can be added (stock/limit reached).")
    else:
        messages.success(request, f"Added {product['name']} to your cart.")
    services.log_event(request, services.EVENT_ADD_TO_CART, product_id=product_id, quantity=quantity, size=size)
    return _safe_next(request)


@require_POST
def cart_update(request, key):
    cart = Cart(request)
    item = cart.data.get(key)
    if item is None:
        return redirect("cart:detail")
    quantity = _parse_quantity(request.POST.get("quantity"), default=item["quantity"])
    try:
        product = services.get_product(item["product_id"])
    except CatalogUnavailable:
        messages.error(request, "The catalog is unavailable right now. Please try again.")
        return redirect("cart:detail")
    if product is None or quantity <= 0:
        cart.remove(key)
        messages.info(request, "Item removed from your cart.")
    else:
        new_quantity = cart.add(product, quantity=quantity, size=item["size"], replace=True)
        if new_quantity < quantity:
            messages.warning(request, f"Only {new_quantity} of {product['name']} available.")
    return redirect("cart:detail")


@require_POST
def cart_remove(request, key):
    cart = Cart(request)
    item = cart.data.get(key)
    if cart.remove(key):
        services.log_event(request, services.EVENT_REMOVE_FROM_CART, product_id=item["product_id"])
        messages.info(request, "Item removed from your cart.")
    return redirect("cart:detail")
