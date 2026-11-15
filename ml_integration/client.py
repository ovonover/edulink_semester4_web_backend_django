"""
REST client for the Python ML microservice (ml-service/, FastAPI).

Every public function returns ``None`` (or ``False``) when the service is
down, slow or returns invalid data, so callers can fall back to non-ML
behaviour and the website never breaks because of the ML tier.
"""

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class MLServiceError(Exception):
    pass


def _headers():
    headers = {"Accept": "application/json"}
    if settings.ML_SERVICE_API_KEY:
        headers["X-API-Key"] = settings.ML_SERVICE_API_KEY
    return headers


def _request(method, path, payload=None, timeout=None):
    url = settings.ML_SERVICE_URL.rstrip("/") + path
    try:
        response = requests.request(
            method,
            url,
            json=payload,
            headers=_headers(),
            timeout=timeout or settings.ML_SERVICE_TIMEOUT,
        )
        response.raise_for_status()
        return response.json()
    except requests.Timeout:
        logger.warning("ML service timed out: %s %s", method, path)
    except requests.ConnectionError:
        logger.warning("ML service unreachable: %s %s", method, path)
    except requests.HTTPError as exc:
        logger.warning("ML service returned %s for %s %s", exc.response.status_code, method, path)
    except ValueError:
        logger.warning("ML service returned invalid JSON for %s %s", method, path)
    return None


def health():
    """Return the service health payload, or None if it is unavailable."""
    data = _request("GET", "/health", timeout=1.5)
    if isinstance(data, dict) and data.get("status") == "ok":
        return data
    return None


def get_recommendations(user_id, recent_product_ids=(), preferred_categories=(), exclude_ids=(), k=8):
    """Personalised product IDs for a user, or None on failure."""
    data = _request("POST", "/get-recommendations", {
        "user_id": user_id,
        "recent_product_ids": list(recent_product_ids),
        "preferred_categories": list(preferred_categories or []),
        "exclude_ids": list(exclude_ids),
        "k": k,
    })
    if isinstance(data, dict) and isinstance(data.get("recommended_product_ids"), list):
        return [str(i) for i in data["recommended_product_ids"]]
    return None


def get_similar_products(product_id, k=4):
    """IDs of products similar to ``product_id``, or None on failure."""
    data = _request("POST", "/similar-products", {"product_id": str(product_id), "k": k})
    if isinstance(data, dict) and isinstance(data.get("similar_product_ids"), list):
        return [str(i) for i in data["similar_product_ids"]]
    return None


def predict_churn(customers):
    """
    Batch churn prediction.

    ``customers`` is a list of feature dicts (see ml_integration.features).
    Returns a list of {"user_id", "churn_probability", "risk_level"} or None.
    """
    if not customers:
        return []
    data = _request("POST", "/predict-churn", {"customers": customers}, timeout=max(settings.ML_SERVICE_TIMEOUT, 10))
    if isinstance(data, dict) and isinstance(data.get("predictions"), list):
        return data
    return None


def model_metrics():
    """Evaluation metrics for both models, or None on failure."""
    data = _request("GET", "/model-metrics")
    return data if isinstance(data, dict) else None


def reload_recommender():
    """Ask the ML service to rebuild its product similarity index (after catalog edits)."""
    data = _request("POST", "/reload-recommender", timeout=10)
    return bool(isinstance(data, dict) and data.get("status") == "reloaded")
