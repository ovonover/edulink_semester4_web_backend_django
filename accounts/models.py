from django.db import models
from django.contrib.auth.models import User

# Create your models here.
class Profile(models.Model): 
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        db_column="user_id",
        primary_key=True,
        related_name="profile",
    )

    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=20, null=True, blank=True)
    city = models.CharField(max_length=100, null=True, blank=True)
    country = models.CharField(max_length=100, null=True, blank=True)
    tenure_days = models.PositiveIntegerField(default=0)
    total_devices_registered = models.PositiveIntegerField(default=1)
    preferred_categories = models.JSONField(null=True, blank=True)
    demographics = models.JSONField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_profiles"