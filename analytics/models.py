from django.db import models
from django.contrib.auth.models import User

# Create your models here.
class ChurnPrediction(models.Model):
    RISK_CHOICES = (
        ("HIGH", "High"),
        ("MEDIUM", "Medium"),
        ("LOW", "Low"),
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="churn_predictions"
    )

    churn_probability = models.DecimalField(
        max_digits=5,
        decimal_places=4
    )

    risk_level = models.CharField(
        max_length=10,
        choices=RISK_CHOICES
    )

    model_version = models.CharField(
        max_length=50,
        blank=True
    )

    predicted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {self.risk_level}"


class RetentionAction(models.Model):
    STATUS_CHOICES = (
        ("SENT", "Sent"),
        ("OPENED", "Opened"),
        ("REDEEMED", "Redeemed"),
        ("FAILED", "Failed"),
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="retention_actions"
    )

    action_type = models.CharField(max_length=100)
    message = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="SENT"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.action_type} - {self.user.username}"


class ModelMetric(models.Model):
    MODEL_TYPE_CHOICES = (
        ("CHURN", "Churn"),
        ("RECOMMENDATION", "Recommendation"),
    )

    model_type = models.CharField(
        max_length=20,
        choices=MODEL_TYPE_CHOICES
    )

    metric_name = models.CharField(max_length=100)
    metric_value = models.DecimalField(
        max_digits=10,
        decimal_places=4
    )

    model_version = models.CharField(
        max_length=50,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.model_type} - {self.metric_name}"