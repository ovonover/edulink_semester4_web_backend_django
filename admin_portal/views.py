import os
import uuid
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.files.storage import default_storage
from django.db.models import Count, Sum
from django.shortcuts import redirect, render
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_POST

from accounts.decorators import admin_required
from catalog import services as catalog_services
from catalog.services import CatalogUnavailable
from ml_integration import client as ml_client
from ml_integration.features import build_features, customer_queryset
from orders.models import Order


def _as_decimal(value, default="0"):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


@admin_required
def dashboard(request):
    context = {"catalog_error": None, "ml_status": None}
    try:
        counts = catalog_services.catalog_counts()
        context["low_stock"] = catalog_services.low_stock_products(threshold=5, limit=8)
        context["catalog_counts"] = counts
    except CatalogUnavailable:
        context["catalog_error"] = "Product catalog is unavailable."
        context["low_stock"] = []
        context["catalog_counts"] = {}

    context["ml_status"] = ml_client.health()
    context["customer_count"] = User.objects.filter(profile__role="CUSTOMER").count()
    completed = Order.objects.filter(status="COMPLETED")
    context["order_count"] = completed.count()
    context["revenue"] = completed.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    context["recent_orders"] = Order.objects.select_related("user").order_by("-created_at")[:8]
    context["active_users_30d"] = catalog_services.count_active_users(days=30)
    return render(request, "admin_portal/dashboard.html", context)


@admin_required
def churn_monitoring(request):
    users = list(customer_queryset()[:200])
    features = build_features(users) if users else []
    result = ml_client.predict_churn(features) if features else None
    predictions = []
    by_id = {}
    if result and isinstance(result, dict):
        for p in result.get("predictions", []):
            by_id[p.get("user_id")] = p
    for u in users:
        pred = by_id.get(u.id, {})
        predictions.append({
            "user": u,
            "churn_probability": pred.get("churn_probability"),
            "risk_level": pred.get("risk_level", "Unavailable"),
            "orders": getattr(u, "completed_orders", 0) or 0,
            "spend": getattr(u, "completed_spend", 0) or 0,
        })
    predictions.sort(key=lambda x: (x["churn_probability"] is None, -(x["churn_probability"] or 0)))
    return render(request, "admin_portal/churn_monitoring.html", {
        "predictions": predictions,
        "ml_available": result is not None,
    })


def _save_product_image(uploaded_file):
    """Save an uploaded clothing image and return its MEDIA URL, or None."""
    if not uploaded_file:
        return None
    filename = get_valid_filename(uploaded_file.name) or "product-image"
    ext = os.path.splitext(filename)[1].lower() or ".jpg"
    path = f"products/{uuid.uuid4().hex}{ext}"
    saved = default_storage.save(path, uploaded_file)
    url = settings.MEDIA_URL.rstrip("/") + "/" + saved.lstrip("/")
    return url


def _parse_product_form(request, existing_product=None):
    post = request.POST
    name = post.get("name", "").strip()
    category = post.get("category", "").strip()
    description = post.get("description", "").strip()
    price = _as_decimal(post.get("price"), "0")
    stock = max(int(post.get("stock") or 0), 0)
    tags = [t.strip() for t in post.get("tags", "").split(",") if t.strip()]
    sizes = [s.strip() for s in post.get("sizes", "").split(",") if s.strip()]
    colors = [c.strip() for c in post.get("colors", "").split(",") if c.strip()]
    image_url = post.get("image_url", "").strip()
    remove_image = post.get("remove_image") == "on"
    uploaded = request.FILES.get("image_file")
    is_active = post.get("is_active") == "on"

    uploaded_url = _save_product_image(uploaded)
    if remove_image:
        final_image = ""
    elif uploaded_url:
        final_image = uploaded_url
    elif image_url:
        final_image = image_url
    else:
        final_image = (existing_product or {}).get("image_url", "")

    data = {
        "name": name,
        "category": category,
        "description": description,
        "price": float(price),
        "stock": stock,
        "tags": tags,
        "sizes": sizes,
        "colors": colors,
        "is_active": is_active,
        "image_url": final_image,
    }
    return data, name and category and price > 0


@admin_required
def product_management(request):
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category") or None
    try:
        products, total = catalog_services.list_products(q=q, category=category, page=1, page_size=100, include_inactive=True)
        categories = catalog_services.get_categories()
    except CatalogUnavailable:
        return render(request, "admin_portal/product_management.html", {
            "catalog_error": "Catalog unavailable.",
            "products": [], "categories": [], "q": q, "selected_category": category, "total": 0,
        })
    return render(request, "admin_portal/product_management.html", {
        "products": products, "categories": categories, "q": q,
        "selected_category": category, "total": total,
    })


@admin_required
def add_product(request):
    if request.method == "POST":
        data, valid = _parse_product_form(request)
        if not valid:
            messages.error(request, "Name, category and a positive price are required.")
        else:
            try:
                pid = catalog_services.create_product(data)
                ml_client.reload_recommender()
                messages.success(request, f"Clothing item {pid} added to the catalog.")
                return redirect("admin_portal:product_management")
            except CatalogUnavailable:
                messages.error(request, "Could not add product: catalog unavailable.")
    return render(request, "admin_portal/add_product.html", {"mode": "add", "product": {}})


@admin_required
def edit_product(request, product_id):
    try:
        product = catalog_services.get_product(product_id, include_inactive=True)
    except CatalogUnavailable:
        messages.error(request, "Catalog unavailable.")
        return redirect("admin_portal:product_management")
    if not product:
        messages.error(request, "Product not found.")
        return redirect("admin_portal:product_management")

    if request.method == "POST":
        data, valid = _parse_product_form(request, existing_product=product)
        if not valid:
            messages.error(request, "Name, category and a positive price are required.")
        else:
            try:
                catalog_services.update_product(product_id, data)
                ml_client.reload_recommender()
                messages.success(request, f"{data['name']} updated.")
                return redirect("admin_portal:product_management")
            except CatalogUnavailable:
                messages.error(request, "Could not update product: catalog unavailable.")
        product = {**product, **data, "price": Decimal(str(data.get("price", 0)))}

    # for form rendering convenience
    product["tags_str"] = ", ".join(product.get("tags", []))
    product["sizes_str"] = ", ".join(product.get("sizes", []))
    product["colors_str"] = ", ".join(product.get("colors", []))
    return render(request, "admin_portal/edit_product.html", {"mode": "edit", "product": product})


@admin_required
@require_POST
def toggle_product(request, product_id):
    active = request.POST.get("active") == "1"
    try:
        catalog_services.set_product_active(product_id, active)
        ml_client.reload_recommender()
        messages.success(request, "Product visibility updated.")
    except CatalogUnavailable:
        messages.error(request, "Catalog unavailable.")
    return redirect("admin_portal:product_management")


@admin_required
@require_POST
def update_stock(request, product_id):
    try:
        stock = max(int(request.POST.get("stock", 0)), 0)
        catalog_services.set_stock(product_id, stock)
        messages.success(request, "Stock updated.")
    except (TypeError, ValueError):
        messages.error(request, "Invalid stock value.")
    except CatalogUnavailable:
        messages.error(request, "Catalog unavailable.")
    return redirect("admin_portal:product_management")


@admin_required
def model_metrics(request):
    metrics = ml_client.model_metrics()
    health = ml_client.health()
    return render(request, "admin_portal/model_metrics.html", {
        "metrics": metrics,
        "health": health,
        "ml_available": metrics is not None,
    })