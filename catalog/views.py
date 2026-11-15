import math
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import services
from .recommendations import recommended_for_user, similar_to
from .services import CatalogUnavailable


def _catalog_down(request, template, context=None):
    context = context or {}
    context["catalog_error"] = "The product catalog is temporarily unavailable. Please try again shortly."
    return render(request, template, context, status=503)


def home(request):
    try:
        recommended, rec_source = recommended_for_user(request.user, k=8)
        new_arrivals, _ = services.list_products(sort="newest", page_size=4)
        top_rated, _ = services.list_products(sort="rating", page_size=4)
        categories = services.get_categories()
    except CatalogUnavailable:
        return _catalog_down(request, "home.html")
    return render(request, "home.html", {
        "recommended": recommended,
        "rec_source": rec_source,
        "new_arrivals": new_arrivals,
        "top_rated": top_rated,
        "categories": categories,
    })


def _parse_price(value):
    if value in (None, ""):
        return None
    try:
        price = Decimal(value)
    except InvalidOperation:
        return None
    return price if price >= 0 else None


def product_list(request):
    params = request.GET
    q = params.get("q", "").strip()
    category = params.get("category") or None
    tag = params.get("tag") or None
    min_price = _parse_price(params.get("min_price"))
    max_price = _parse_price(params.get("max_price"))
    sort = params.get("sort", "newest")
    if sort not in services.SORT_OPTIONS:
        sort = "newest"
    try:
        page = max(int(params.get("page", 1)), 1)
    except ValueError:
        page = 1

    try:
        products, total = services.list_products(
            q=q, category=category, min_price=min_price, max_price=max_price,
            tag=tag, sort=sort, page=page,
        )
        categories = services.get_categories()
        tags = services.get_tags()
    except CatalogUnavailable:
        return _catalog_down(request, "catalog/product_list.html")

    if q and page == 1:
        services.log_event(request, services.EVENT_SEARCH, query=q, results=total)

    num_pages = max(math.ceil(total / services.PAGE_SIZE), 1)
    query_without_page = params.copy()
    query_without_page.pop("page", None)

    return render(request, "catalog/product_list.html", {
        "products": products,
        "total": total,
        "categories": categories,
        "tags": tags,
        "q": q,
        "selected_category": category,
        "selected_tag": tag,
        "min_price": min_price if min_price is not None else "",
        "max_price": max_price if max_price is not None else "",
        "sort": sort,
        "sort_options": [
            ("newest", "Newest"), ("price_asc", "Price: low to high"),
            ("price_desc", "Price: high to low"), ("rating", "Top rated"), ("name", "Name"),
        ],
        "page": page,
        "num_pages": num_pages,
        "page_range": range(1, num_pages + 1),
        "querystring": query_without_page.urlencode(),
    })


def product_detail(request, product_id):
    try:
        product = services.get_product(product_id)
        if product is None:
            raise Http404("Product not found")
        similar, similar_source = similar_to(product, k=4)
        reviews = services.get_reviews(product_id)
        has_purchased = (
            request.user.is_authenticated
            and request.user.orders.filter(status="COMPLETED", items__product_id=product_id).exists()
        )
        already_reviewed = request.user.is_authenticated and services.user_has_reviewed(product_id, request.user.id)
        can_review = has_purchased and not already_reviewed
    except CatalogUnavailable:
        return _catalog_down(request, "catalog/product_detail.html")

    services.log_event(request, services.EVENT_VIEW, product_id=product_id, category=product["category"])

    return render(request, "catalog/product_detail.html", {
        "product": product,
        "similar": similar,
        "similar_source": similar_source,
        "reviews": reviews,
        "can_review": can_review,
        "has_purchased": has_purchased,
        "already_reviewed": already_reviewed,
        "rating_range": range(1, 6),
    })


@login_required
@require_POST
def add_review(request, product_id):
    try:
        rating = int(request.POST.get("rating", 0))
    except ValueError:
        rating = 0
    comment = request.POST.get("comment", "").strip()[:1000]

    if not 1 <= rating <= 5:
        messages.error(request, "Please choose a rating between 1 and 5.")
        return redirect("catalog:product_detail", product_id=product_id)

    purchased = request.user.orders.filter(status="COMPLETED", items__product_id=product_id).exists()
    if not purchased:
        messages.error(request, "You can only review products you have purchased.")
        return redirect("catalog:product_detail", product_id=product_id)

    try:
        if services.user_has_reviewed(product_id, request.user.id):
            messages.info(request, "You have already reviewed this product.")
        else:
            services.add_review(product_id, request.user.id, request.user.username, rating, comment)
            messages.success(request, "Thanks for your review!")
    except CatalogUnavailable:
        messages.error(request, "Could not save your review right now. Please try again later.")
    return redirect("catalog:product_detail", product_id=product_id)
