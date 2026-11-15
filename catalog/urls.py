from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("", views.product_list, name="product_list"),
    path("<str:product_id>/", views.product_detail, name="product_detail"),
    path("<str:product_id>/review/", views.add_review, name="add_review"),
]
