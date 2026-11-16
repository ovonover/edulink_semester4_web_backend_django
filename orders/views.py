from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from cart.cart import Cart
from catalog import services
from catalog.services import CatalogUnavailable, InsufficientStock

from .models import Order, OrderItem


@login_required
def checkout(request):
    cart = Cart(request)
    try:
        lines, total = cart.lines()
    except CatalogUnavailable:
        messages.error(request, "The clothes catalog is temporarily unavailable. Please try again soon.")
        return redirect("cart:detail")

    if not lines:
        messages.info(request, "Your cart is empty. Add some clothes before checking out.")
        return redirect("catalog:product_list")

    if request.method == "POST":
        # Re-validate against live catalog and reserve stock atomically.
        try:
            fresh_lines, fresh_total = cart.lines()
        except CatalogUnavailable:
            messages.error(request, "Could not verify stock right now. Please try again.")
            return redirect("cart:detail")
        if not fresh_lines:
            messages.error(request, "Your cart is empty.")
            return redirect("catalog:product_list")

        issues = [l for l in fresh_lines if l["exceeds_stock"] or not l["product"]["in_stock"]]
        if issues:
            for l in issues:
                messages.error(request, f"Not enough stock for {l['product']['name']} (size {l['size'] or 'N/A'}).")
            return redirect("cart:detail")

        reserve_items = [(l["product"]["id"], l["quantity"], l["product"]["name"]) for l in fresh_lines]
        try:
            with transaction.atomic():
                services.reserve_stock(reserve_items)
                order = Order.objects.create(
                    user=request.user,
                    status="COMPLETED",
                    total_amount=fresh_total,
                )
                items = [
                    OrderItem(
                        order=order,
                        product_id=l["product"]["id"],
                        product_name=l["product"]["name"],
                        category=l["product"].get("category", ""),
                        price=l["product"]["price"],
                        quantity=l["quantity"],
                    )
                    for l in fresh_lines
                ]
                OrderItem.objects.bulk_create(items)
        except InsufficientStock as exc:
            messages.error(request, str(exc))
            return redirect("cart:detail")
        except CatalogUnavailable:
            messages.error(request, "Checkout failed because the catalog is unavailable. Please try again.")
            return redirect("cart:detail")

        for l in fresh_lines:
            services.log_event(
                request, services.EVENT_PURCHASE,
                product_id=l["product"]["id"], quantity=l["quantity"],
                price=str(l["product"]["price"]), order_id=order.id,
            )
        cart.clear()
        messages.success(request, f"Order #{order.id} placed successfully! Your clothes are on the way.")
        return redirect("orders:detail", order_id=order.id)

    return render(request, "orders/checkout.html", {"lines": lines, "total": total})


@login_required
def order_history(request):
    orders = request.user.orders.prefetch_related("items").order_by("-created_at")
    product_ids = {item.product_id for order in orders for item in order.items.all()}
    reviewed_ids = services.reviewed_product_ids(request.user.id, product_ids)
    return render(request, "orders/order_history.html", {"orders": orders, "reviewed_ids": reviewed_ids})


@login_required
def order_detail(request, order_id):
    order = get_object_or_404(Order.objects.prefetch_related("items"), id=order_id, user=request.user)
    product_ids = [item.product_id for item in order.items.all()]
    reviewed_ids = services.reviewed_product_ids(request.user.id, product_ids)
    return render(request, "orders/order_detail.html", {"order": order, "reviewed_ids": reviewed_ids})