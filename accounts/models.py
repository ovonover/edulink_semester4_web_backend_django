from django.contrib.auth.models import User
from django.contrib.auth.signals import user_logged_in
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone


class Profile(models.Model):
    ROLE_CUSTOMER = "CUSTOMER"
    ROLE_ADMIN = "ADMIN"
    ROLE_CHOICES = (
        (ROLE_CUSTOMER, "Customer"),
        (ROLE_ADMIN, "Admin"),
    )

    GENDER_CHOICES = (
        ("", "Prefer not to say"),
        ("Female", "Female"),
        ("Male", "Male"),
        ("Other", "Other"),
    )

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        db_column="user_id",
        primary_key=True,
        related_name="profile",
    )

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_CUSTOMER, db_index=True)

    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=20, null=True, blank=True, choices=GENDER_CHOICES)
    city = models.CharField(max_length=100, null=True, blank=True)
    country = models.CharField(max_length=100, null=True, blank=True)
    tenure_days = models.PositiveIntegerField(default=0)
    total_devices_registered = models.PositiveIntegerField(default=1)
    preferred_categories = models.JSONField(null=True, blank=True)
    demographics = models.JSONField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_profiles"

    def __str__(self):
        return f"{self.user.username} ({self.role})"

    @property
    def is_admin(self):
        return self.role == self.ROLE_ADMIN

    @property
    def age(self):
        if not self.date_of_birth:
            return None
        today = timezone.localdate()
        dob = self.date_of_birth
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    def refresh_tenure(self, save=True):
        self.tenure_days = max((timezone.now() - self.user.date_joined).days, 0)
        if save:
            self.save(update_fields=["tenure_days", "updated_at"])


def is_portal_admin(user):
    """True for users allowed into the admin portal (ADMIN role or Django superuser)."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    profile = getattr(user, "profile", None)
    return profile is not None and profile.role == Profile.ROLE_ADMIN


@receiver(post_save, sender=User)
def create_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.get_or_create(
            user=instance,
            defaults={"role": Profile.ROLE_ADMIN if instance.is_superuser else Profile.ROLE_CUSTOMER},
        )


@receiver(user_logged_in)
def track_login(sender, request, user, **kwargs):
    """Keep tenure up to date and count distinct devices (user agents) the user logs in from."""
    profile, _ = Profile.objects.get_or_create(user=user)
    profile.refresh_tenure(save=False)

    user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:255] if request else ""
    if user_agent:
        demographics = profile.demographics or {}
        devices = demographics.get("devices", [])
        if user_agent not in devices:
            devices.append(user_agent)
            demographics["devices"] = devices[-20:]
            profile.demographics = demographics
            profile.total_devices_registered = max(profile.total_devices_registered, len(devices))
    profile.save()
