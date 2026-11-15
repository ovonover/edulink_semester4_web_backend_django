from django.contrib import admin

from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "city", "country", "tenure_days", "total_devices_registered")
    list_filter = ("role", "gender", "country")
    search_fields = ("user__username", "user__email", "city")
