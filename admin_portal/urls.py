from django.urls import path

from . import views

app_name = "admin_portal"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("analytics/", views.users_analytics, name="users_analytics"),
    path("churn/", views.churn_monitoring, name="churn_monitoring"),
    path("products/", views.product_management, name="product_management"),
    path("products/add/", views.add_product, name="add_product"),
    path("products/<str:product_id>/edit/", views.edit_product, name="edit_product"),
    path("products/<str:product_id>/toggle/", views.toggle_product, name="toggle_product"),
    path("products/<str:product_id>/stock/", views.update_stock, name="update_stock"),
    path("metrics/", views.model_metrics, name="model_metrics"),
]