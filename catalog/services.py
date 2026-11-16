"""
MongoDB data access for the product catalog, reviews and clickstream events.

Collections (database = settings.MONGODB_DATABASE):
    products            one document per product, _id is a string such as "P0001"
    reviews             {product_id, user_id, username, rating, comment, created_at}
    clickstream_events  {user_id, product_id, event_type, session_id, metadata, timestamp}

Products are exposed to templates with an extra ``id`` key because Django
templates cannot read attributes that start with an underscore (``_id``).
"""

import logging
import re
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.utils import timezone
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument
from pymongo.errors import PyMongoError

logger = logging.getLogger(__name__)

EVENT_VIEW = "VIEW"
EVENT_SEARCH = "SEARCH"
EVENT_ADD_TO_CART = "ADD_TO_CART"
EVENT_REMOVE_FROM_CART = "REMOVE_FROM_CART"
EVENT_PURCHASE = "PURCHASE"
EVENT_LOGIN = "LOGIN"

PAGE_SIZE = 12

SORT_OPTIONS = {
    "newest": [("created_at", DESCENDING)],
    "price_asc": [("price", ASCENDING)],
    "price_desc": [("price", DESCENDING)],
    "rating": [("rating", DESCENDING), ("rating_count", DESCENDING)],
    "name": [("name", ASCENDING)],
}


class CatalogUnavailable(Exception):
    """Raised when MongoDB cannot be reached."""


class InsufficientStock(Exception):
    def __init__(self, product_name):
        super().__init__(f"Not enough stock for {product_name}.")
        self.product_name = product_name


_client = None


def get_db():
    global _client
    if _client is None:
        _client = MongoClient(settings.MONGODB_URI, serverSelectionTimeoutMS=2000, tz_aware=True)
    return _client[settings.MONGODB_DATABASE]


def products_col():
    return get_db()["products"]


def reviews_col():
    return get_db()["reviews"]


def events_col():
    return get_db()["clickstream_events"]


def ensure_indexes():
    db = get_db()
    db.products.create_index([("category", ASCENDING)])
    db.products.create_index([("tags", ASCENDING)])
    db.products.create_index([("price", ASCENDING)])
    db.products.create_index([("is_active", ASCENDING)])
    db.products.create_index([("name", "text"), ("description", "text"), ("tags", "text")])
    db.reviews.create_index([("product_id", ASCENDING), ("created_at", DESCENDING)])
    db.clickstream_events.create_index([("user_id", ASCENDING), ("timestamp", DESCENDING)])
    db.clickstream_events.create_index([("product_id", ASCENDING)])
    db.clickstream_events.create_index([("event_type", ASCENDING)])


def _normalize(doc):
    if doc is None:
        return None
    doc["id"] = str(doc["_id"])
    doc.setdefault("tags", [])
    doc.setdefault("sizes", [])
    doc.setdefault("colors", [])
    doc.setdefault("specifications", {})
    doc.setdefault("rating", 0)
    doc.setdefault("rating_count", 0)
    doc.setdefault("stock", 0)
    doc["in_stock"] = doc["stock"] > 0
    doc["low_stock"] = 0 < doc["stock"] <= 5
    doc["price"] = Decimal(str(doc.get("price", 0))).quantize(Decimal("0.01"))
    return doc


def _wrap(func):
    def inner(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except PyMongoError as exc:
            logger.error("MongoDB error in %s: %s", func.__name__, exc)
            raise CatalogUnavailable("The product catalog is temporarily unavailable.") from exc

    inner.__name__ = func.__name__
    inner.__doc__ = func.__doc__
    return inner


# --------------------------------------------------------------------------- #
# Product queries
# --------------------------------------------------------------------------- #

def _build_filter(q=None, category=None, min_price=None, max_price=None, tag=None, include_inactive=False):
    query = {}
    if not include_inactive:
        query["is_active"] = {"$ne": False}
    if q:
        pattern = re.compile(re.escape(q.strip()), re.IGNORECASE)
        query["$or"] = [{"name": pattern}, {"description": pattern}, {"tags": pattern}, {"category": pattern}]
    if category:
        query["category"] = category
    if tag:
        query["tags"] = tag
    price = {}
    if min_price is not None:
        price["$gte"] = float(min_price)
    if max_price is not None:
        price["$lte"] = float(max_price)
    if price:
        query["price"] = price
    return query


@_wrap
def list_products(q=None, category=None, min_price=None, max_price=None, tag=None,
                  sort="newest", page=1, page_size=PAGE_SIZE, include_inactive=False):
    """Return (products, total_count) for a filtered, sorted, paginated query."""
    query = _build_filter(q, category, min_price, max_price, tag, include_inactive)
    sort_spec = SORT_OPTIONS.get(sort, SORT_OPTIONS["newest"]) + [("_id", ASCENDING)]
    total = products_col().count_documents(query)
    page = max(int(page or 1), 1)
    cursor = products_col().find(query).sort(sort_spec).skip((page - 1) * page_size).limit(page_size)
    return [_normalize(d) for d in cursor], total


@_wrap
def get_product(product_id, include_inactive=False):
    query = {"_id": str(product_id)}
    if not include_inactive:
        query["is_active"] = {"$ne": False}
    return _normalize(products_col().find_one(query))


@_wrap
def get_products_by_ids(product_ids, only_in_stock=False):
    """Fetch products preserving the order of ``product_ids``."""
    ids = [str(i) for i in product_ids]
    if not ids:
        return []
    query = {"_id": {"$in": ids}, "is_active": {"$ne": False}}
    if only_in_stock:
        query["stock"] = {"$gt": 0}
    by_id = {d["_id"]: _normalize(d) for d in products_col().find(query)}
    return [by_id[i] for i in ids if i in by_id]


@_wrap
def get_categories():
    return sorted(c for c in products_col().distinct("category", {"is_active": {"$ne": False}}) if c)


@_wrap
def get_tags():
    return sorted(t for t in products_col().distinct("tags", {"is_active": {"$ne": False}}) if t)


@_wrap
def get_price_bounds():
    rows = list(products_col().aggregate([
        {"$match": {"is_active": {"$ne": False}}},
        {"$group": {"_id": None, "min": {"$min": "$price"}, "max": {"$max": "$price"}}},
    ]))
    if not rows:
        return 0, 0
    return rows[0]["min"], rows[0]["max"]


@_wrap
def popular_products(limit=8, exclude_ids=(), category=None):
    """Fallback recommendations: most purchased/viewed products, then best rated."""
    exclude = [str(i) for i in exclude_ids]
    pipeline = [
        {"$match": {"event_type": {"$in": [EVENT_PURCHASE, EVENT_ADD_TO_CART, EVENT_VIEW]},
                    "product_id": {"$nin": exclude}}},
        {"$group": {"_id": "$product_id", "score": {"$sum": {"$switch": {
            "branches": [
                {"case": {"$eq": ["$event_type", EVENT_PURCHASE]}, "then": 5},
                {"case": {"$eq": ["$event_type", EVENT_ADD_TO_CART]}, "then": 3},
            ],
            "default": 1,
        }}}}},
        {"$sort": {"score": -1}},
        {"$limit": limit * 4},
    ]
    ranked_ids = [row["_id"] for row in events_col().aggregate(pipeline)]
    products = get_products_by_ids(ranked_ids, only_in_stock=True)
    if category:
        products = [p for p in products if p["category"] == category]
    products = products[:limit]

    if len(products) < limit:
        seen = set(exclude) | {p["id"] for p in products}
        query = {"is_active": {"$ne": False}, "stock": {"$gt": 0}, "_id": {"$nin": list(seen)}}
        if category:
            query["category"] = category
        extra = products_col().find(query).sort([("rating", DESCENDING), ("rating_count", DESCENDING)])
        products += [_normalize(d) for d in extra.limit(limit - len(products))]
    return products


@_wrap
def similar_products_fallback(product, limit=4):
    """Fallback for 'similar items' when the ML service is unavailable: same category, shared tags."""
    docs = products_col().find({
        "_id": {"$ne": product["id"]},
        "category": product["category"],
        "is_active": {"$ne": False},
    })
    tags = set(product.get("tags", []))
    scored = sorted(
        (_normalize(d) for d in docs),
        key=lambda p: (len(tags & set(p["tags"])), p["rating"]),
        reverse=True,
    )
    return scored[:limit]


# --------------------------------------------------------------------------- #
# Product management (admin portal)
# --------------------------------------------------------------------------- #

@_wrap
def next_product_id():
    last = products_col().find({"_id": {"$regex": r"^P\d+$"}}).sort("_id", DESCENDING).limit(1)
    last = list(last)
    number = int(last[0]["_id"][1:]) + 1 if last else 1
    return f"P{number:04d}"


@_wrap
def create_product(data):
    now = timezone.now()
    doc = dict(data)
    doc["_id"] = next_product_id()
    doc.setdefault("rating", 0.0)
    doc.setdefault("rating_count", 0)
    doc.setdefault("is_active", True)
    doc["created_at"] = now
    doc["updated_at"] = now
    products_col().insert_one(doc)
    return doc["_id"]


@_wrap
def update_product(product_id, data):
    update = dict(data)
    update["updated_at"] = timezone.now()
    result = products_col().update_one({"_id": str(product_id)}, {"$set": update})
    return result.matched_count == 1


@_wrap
def set_product_active(product_id, active):
    return update_product(product_id, {"is_active": bool(active)})


@_wrap
def set_stock(product_id, stock):
    return update_product(product_id, {"stock": max(int(stock), 0)})


@_wrap
def reserve_stock(items):
    """
    Atomically decrement stock for each (product_id, quantity, name) tuple.
    If any item lacks stock, already-reserved items are released and
    InsufficientStock is raised.
    """
    reserved = []
    for product_id, quantity, name in items:
        result = products_col().find_one_and_update(
            {"_id": str(product_id), "stock": {"$gte": quantity}, "is_active": {"$ne": False}},
            {"$inc": {"stock": -quantity}},
            return_document=ReturnDocument.AFTER,
        )
        if result is None:
            release_stock(reserved)
            raise InsufficientStock(name)
        reserved.append((product_id, quantity, name))
    return reserved


@_wrap
def release_stock(items):
    for product_id, quantity, _name in items:
        products_col().update_one({"_id": str(product_id)}, {"$inc": {"stock": quantity}})


@_wrap
def low_stock_products(threshold=5, limit=10):
    cursor = products_col().find({"is_active": {"$ne": False}, "stock": {"$lte": threshold}}).sort("stock", ASCENDING)
    return [_normalize(d) for d in cursor.limit(limit)]


@_wrap
def catalog_counts():
    return {
        "products": products_col().count_documents({"is_active": {"$ne": False}}),
        "out_of_stock": products_col().count_documents({"is_active": {"$ne": False}, "stock": {"$lte": 0}}),
    }


# --------------------------------------------------------------------------- #
# Reviews
# --------------------------------------------------------------------------- #

@_wrap
def get_reviews(product_id, limit=20):
    cursor = reviews_col().find({"product_id": str(product_id)}).sort("created_at", DESCENDING).limit(limit)
    reviews = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        reviews.append(doc)
    return reviews


@_wrap
def user_has_reviewed(product_id, user_id):
    return reviews_col().count_documents({"product_id": str(product_id), "user_id": user_id}, limit=1) > 0


def reviewed_product_ids(user_id, product_ids=None):
    """Return a set of product IDs the user has reviewed. Never raises."""
    if not user_id:
        return set()
    try:
        query = {"user_id": user_id}
        if product_ids is not None:
            ids = [str(i) for i in product_ids]
            if not ids:
                return set()
            query["product_id"] = {"$in": ids}
        docs = reviews_col().find(query, {"product_id": 1})
        return {str(d["product_id"]) for d in docs if d.get("product_id")}
    except PyMongoError as exc:
        logger.warning("Could not read reviewed product IDs for user %s: %s", user_id, exc)
        return set()


@_wrap
def add_review(product_id, user_id, username, rating, comment):
    reviews_col().insert_one({
        "product_id": str(product_id),
        "user_id": user_id,
        "username": username,
        "rating": int(rating),
        "comment": comment,
        "created_at": timezone.now(),
    })
    _recalculate_rating(product_id)


def _recalculate_rating(product_id):
    rows = list(reviews_col().aggregate([
        {"$match": {"product_id": str(product_id)}},
        {"$group": {"_id": None, "avg": {"$avg": "$rating"}, "count": {"$sum": 1}}},
    ]))
    if rows:
        products_col().update_one(
            {"_id": str(product_id)},
            {"$set": {"rating": round(rows[0]["avg"], 2), "rating_count": rows[0]["count"]}},
        )


# --------------------------------------------------------------------------- #
# Clickstream
# --------------------------------------------------------------------------- #

def log_event(request, event_type, product_id=None, **metadata):
    """Record a clickstream event. Never raises: tracking must not break the page."""
    try:
        user_id = request.user.id if request.user.is_authenticated else None
        if not request.session.session_key:
            request.session.save()
        events_col().insert_one({
            "user_id": user_id,
            "product_id": str(product_id) if product_id else None,
            "event_type": event_type,
            "session_id": request.session.session_key,
            "metadata": metadata,
            "timestamp": timezone.now(),
        })
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not log clickstream event %s: %s", event_type, exc)


def recent_product_ids_for_user(user_id, limit=10):
    """Most recent distinct products the user viewed, added to cart or bought."""
    try:
        cursor = events_col().find(
            {"user_id": user_id, "product_id": {"$ne": None},
             "event_type": {"$in": [EVENT_VIEW, EVENT_ADD_TO_CART, EVENT_PURCHASE]}},
            {"product_id": 1},
        ).sort("timestamp", DESCENDING).limit(200)
        seen = []
        for doc in cursor:
            if doc["product_id"] not in seen:
                seen.append(doc["product_id"])
            if len(seen) >= limit:
                break
        return seen
    except PyMongoError as exc:
        logger.warning("Could not read clickstream for user %s: %s", user_id, exc)
        return []


def activity_stats(user_ids, days=30):
    """
    Per-user engagement over the last ``days``: {user_id: {"sessions": n, "views": n, "cart_adds": n}}.
    Returns an empty dict when MongoDB is unavailable.
    """
    since = timezone.now() - timedelta(days=days)
    try:
        rows = events_col().aggregate([
            {"$match": {"user_id": {"$in": list(user_ids)}, "timestamp": {"$gte": since}}},
            {"$group": {
                "_id": "$user_id",
                "sessions": {"$addToSet": "$session_id"},
                "views": {"$sum": {"$cond": [{"$eq": ["$event_type", EVENT_VIEW]}, 1, 0]}},
                "cart_adds": {"$sum": {"$cond": [{"$eq": ["$event_type", EVENT_ADD_TO_CART]}, 1, 0]}},
            }},
        ])
        return {
            r["_id"]: {"sessions": len(r["sessions"]), "views": r["views"], "cart_adds": r["cart_adds"]}
            for r in rows
        }
    except PyMongoError as exc:
        logger.warning("Could not compute activity stats: %s", exc)
        return {}


def count_active_users(days=30):
    since = timezone.now() - timedelta(days=days)
    try:
        return len(events_col().distinct("user_id", {"user_id": {"$ne": None}, "timestamp": {"$gte": since}}))
    except PyMongoError:
        return None
