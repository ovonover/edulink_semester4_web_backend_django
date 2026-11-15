"""Glue between the ML service and the catalog, with non-ML fallbacks."""

from ml_integration import client as ml_client

from . import services


def recommended_for_user(user, k=8, exclude_ids=()):
    """
    Return (products, source) where source is "ml" or "fallback".
    Anonymous users and ML outages get popular products.
    """
    exclude_ids = [str(i) for i in exclude_ids]
    if user.is_authenticated:
        recent = services.recent_product_ids_for_user(user.id)
        profile = getattr(user, "profile", None)
        preferred = (profile.preferred_categories or []) if profile else []
        ids = ml_client.get_recommendations(
            user.id, recent_product_ids=recent, preferred_categories=preferred,
            exclude_ids=exclude_ids, k=k,
        )
        if ids:
            products = services.get_products_by_ids(ids, only_in_stock=True)
            if products:
                return products[:k], "ml"
        category = preferred[0] if preferred else None
        return services.popular_products(limit=k, exclude_ids=exclude_ids, category=category) or \
            services.popular_products(limit=k, exclude_ids=exclude_ids), "fallback"
    return services.popular_products(limit=k, exclude_ids=exclude_ids), "fallback"


def similar_to(product, k=4):
    ids = ml_client.get_similar_products(product["id"], k=k)
    if ids:
        products = services.get_products_by_ids(ids)
        if products:
            return products[:k], "ml"
    return services.similar_products_fallback(product, limit=k), "fallback"
