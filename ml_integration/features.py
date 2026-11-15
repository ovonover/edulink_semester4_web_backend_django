"""Build churn-model feature vectors for customers from MySQL orders and MongoDB clickstream."""

from django.contrib.auth.models import User
from django.db.models import Count, Max, Q, Sum
from django.utils import timezone

from catalog import services as catalog_services

FEATURE_NAMES = [
    "tenure_days",
    "total_orders",
    "days_since_last_order",
    "total_spend",
    "avg_order_value",
    "sessions_last_30d",
    "views_last_30d",
    "device_count",
]


def customer_queryset():
    return (
        User.objects.filter(profile__role="CUSTOMER", is_active=True)
        .select_related("profile")
        .annotate(
            completed_orders=Count("orders", filter=Q(orders__status="COMPLETED")),
            completed_spend=Sum("orders__total_amount", filter=Q(orders__status="COMPLETED")),
            last_order_at=Max("orders__created_at", filter=Q(orders__status="COMPLETED")),
        )
    )


def build_features(users):
    """Return a list of feature dicts (one per user) ready to send to /predict-churn."""
    users = list(users)
    now = timezone.now()
    activity = catalog_services.activity_stats([u.id for u in users])
    rows = []
    for user in users:
        tenure = max((now - user.date_joined).days, 0)
        orders = user.completed_orders or 0
        spend = float(user.completed_spend or 0)
        if user.last_order_at:
            since_last = max((now - user.last_order_at).days, 0)
        else:
            since_last = tenure  # never ordered: inactive for their whole tenure
        stats = activity.get(user.id, {})
        rows.append({
            "user_id": user.id,
            "tenure_days": tenure,
            "total_orders": orders,
            "days_since_last_order": since_last,
            "total_spend": round(spend, 2),
            "avg_order_value": round(spend / orders, 2) if orders else 0.0,
            "sessions_last_30d": stats.get("sessions", 0),
            "views_last_30d": stats.get("views", 0),
            "device_count": getattr(user.profile, "total_devices_registered", 1) or 1,
        })
    return rows
