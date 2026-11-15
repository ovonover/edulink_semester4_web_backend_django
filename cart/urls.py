from django.urls import path

from . import views

app_name = "cart"

urlpatterns = [
    path("", views.cart_detail, name="detail"),
    path("add/<str:product_id>/", views.cart_add, name="add"),
    path("update/<str:key>/", views.cart_update, name="update"),
    path("remove/<str:key>/", views.cart_remove, name="remove"),
]
