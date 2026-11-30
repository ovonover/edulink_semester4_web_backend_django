
<a align="center" href="https://github.com/ovonover/edulink_semester4_web_backend_django">
    <h1>
        Clothes Django Backend + Frontend Website
    </h1>
</a>
Thread & Trend — a clothes e-commerce web application built with Django, with a
separate Python/FastAPI ML microservice for recommendations and churn prediction.


## Table of contents

1. [What this project does](#1-what-this-project-does)
2. [Technology stack](#2-technology-stack)
3. [Architecture and data ownership](#3-architecture-and-data-ownership)
4. [Prerequisites](#4-prerequisites)
5. [Local setup and run](#5-local-setup-and-run)
6. [Environment variables](#6-environment-variables)
7. [URL map](#7-url-map)
8. [Feature walkthrough](#8-feature-walkthrough)
9. [Reviews and product images](#9-reviews-and-product-images).
10. [Useful commands](#10-useful-commands)
11. [Troubleshooting](#11-troubleshooting)
12. [Notes](#12-notes)



## 1. What this project does

A server-rendered clothes store where customers can browse, filter, and buy
clothing, place simulated orders, and write verified reviews after purchase.
Admins get a role-gated portal for catalog management, inventory, user
analytics, churn monitoring, and ML model metrics. A separate FastAPI service
provides personalized recommendations and churn scoring; when it is offline the
site automatically falls back to non-ML behavior.


## 2. Technology stack

| Layer | Technology |
|---|---|
| Web framework | Django 6.1.3 (MVT, server-rendered templates) |
| Frontend | Bootstrap 5.3, custom CSS/JS, Chart.js (admin analytics) |
| Relational DB | MySQL (`clothes_db`) via `mysqlclient` — users, profiles, orders |
| Document DB | MongoDB (`clothes_events`) via `pymongo` — products, reviews, clickstream |
| ML service | FastAPI + scikit-learn + pandas (separate `ml-service/` repo folder) |
| Config | `python-dotenv` (`.env`), environment variables |
| HTTP client | `requests` (Django → ML service) |


## 3. Architecture and data ownership

```
Browser
   |  HTML forms / pages
Django (this project)  ---- JSON over HTTP (X-API-Key) ---->  FastAPI ML service
   |                                                            |
   +--- ORM ---> MySQL: auth_user, user_profiles, orders, order_items
   |
   +--- pymongo ---> MongoDB: products, reviews, clickstream_events
```

The two data stores have different jobs:

- **MySQL** is transactional data: Django auth users, `Profile` (role,
  demographics, tenure, device count, preferred categories), `Order` and
  `OrderItem`.
- **MongoDB** is the product catalog and behavioral data: `products`,
  `reviews`, and `clickstream_events`. All catalog writes go through
  `catalog/services.py`; the ML service is a **read-only** consumer of MongoDB.
- **Churn features are built in Django** (`ml_integration/features.py`) from
  both databases and POSTed to the ML service — the ML service does not query
  MySQL. Recommendations/similarity are computed by the ML service from its
  own MongoDB-loaded product index; returned product IDs must be real Mongo
  `_id` strings (e.g. `P0001`).

Key modules:

- `catalog/services.py` — all MongoDB access: product queries, reviews,
  clickstream logging, stock reservation, index creation.
- `catalog/recommendations.py` — ML calls with non-ML fallbacks.
- `ml_integration/client.py` — HTTP client for the 6 ML endpoints.
- `ml_integration/features.py` — the exact 8 churn features.
- `admin_portal/views.py` — dashboard, analytics charts, product CRUD,
  inventory actions, churn scoring, model metrics.

## 4. Prerequisites

- Python 3.11+ with venv support
- MySQL server running with a `clothes_db` database and the user/password from
  `.env`
- MongoDB server running on `localhost:27017` (database `clothes_events`)
- Optional: the FastAPI ML service running on port 8001 (the website works
  without it, using fallbacks)

## 5. Local setup and run

From this `web/` directory:

```bash
# 1. Activate the virtual environment (Windows: .venv\Scripts\activate)
source .venv/bin/activate

# 2. Install dependencies if needed
pip install -r requirements.txt

# 3. Create your .env (see section 7) — never commit the real one
cp .env.example .env        # then fill in real values

# 4. Apply migrations
python manage.py migrate

# 5. Seed demo users, clothes catalog, and sample orders
python manage.py seed_data

# 6. Optional: create your own superuser for /admin/
python manage.py createsuperuser

# 7. Start the development server
python manage.py runserver
```

Open **http://127.0.0.1:8000/**.

Seeded demo accounts (passwords are only applied when the user is first
created):

| Username | Role | Password | Notes |
|---|---|---|---|
| `admin` | ADMIN / superuser | `adminpass123` | full access to `/admin/` and `/portal/` |
| `alice` | CUSTOMER | `alicepass123` | has completed demo orders for the first clothing items |
| `bob` | CUSTOMER | `bobpass123` | has completed demo orders for other items |

## 6. Environment variables

Create `.env` in this directory with the following keys. Use `.env.example`
with placeholders for the repository; fill real values locally.

```env
DJANGO_SECRET_KEY=<generate-a-random-secret>
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost

MYSQL_DATABASE=clothes_db
MYSQL_USER=<db-user>
MYSQL_PASSWORD=<db-password>
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306

MONGODB_URI=mongodb://localhost:27017/
MONGODB_DATABASE=clothes_events

ML_SERVICE_URL=http://127.0.0.1:8001
ML_SERVICE_API_KEY=
ML_SERVICE_TIMEOUT=3
```

`ML_SERVICE_API_KEY` must match the ML service's key if you set one; leave it
empty on both sides to disable the `X-API-Key` header.

## 7. URL map

Defined in `config/urls.py` and app-level `urls.py` files.

| URL | View | Purpose |
|---|---|---|
| `/` | home | recommendations, new arrivals, top rated, categories |
| `/register/`, `/login/`, `/logout/` | accounts | authentication |
| `/profile/` | accounts | account + style preferences, recent orders |
| `/catalog/` | catalog | search, filter, sort, paginate clothes |
| `/catalog/<product_id>/` | catalog | product detail, add-to-cart, reviews |
| `/catalog/<product_id>/review/` | catalog | POST a verified purchase review |
| `/cart/` | cart | cart detail and suggestions |
| `/cart/add/<product_id>/`, `/cart/update/<key>/`, `/cart/remove/<key>/` | cart | POST cart actions |
| `/orders/checkout/` | orders | stock reservation + order creation |
| `/orders/`, `/orders/<id>/` | orders | order history and detail (with review shortcuts) |
| `/portal/` | admin_portal | dashboard |
| `/portal/analytics/` | admin_portal | Chart.js user/order analytics |
| `/portal/churn/` | admin_portal | churn probabilities and risk levels |
| `/portal/products/`, `/add/`, `/<id>/edit/` | admin_portal | catalog CRUD + images |
| `/portal/metrics/` | admin_portal | ML model metrics + service health |
| `/admin/` | Django admin | native ORM admin (orders registered with inline items) |

## 8. Feature walkthrough

**Customer**

- Register/log in; `RoleLoginView` sends ADMIN users to the portal and
  customers to home.
- Browse clothes with search, category/tag/price filters, sorting and
  pagination; clicks are logged as `clickstream_events`.
- Product detail shows stock, sizes, ratings, similar clothes (ML or fallback),
  and reviews. Only users with a completed order for that item can review.
- Add to cart with size and quantity; the cart is session-backed and prices are
  always re-read from MongoDB (never trusted from the session). Quantity is
  capped by stock and a 10-per-item limit.
- Checkout atomically reserves stock in MongoDB, creates `Order`/`OrderItem`
  rows in MySQL in a transaction, logs `PURCHASE` events, and clears the cart.
- Order history/detail show "Write a review" shortcuts for eligible items.

**Admin portal** (ADMIN role or Django superuser only)

- Dashboard: customers, completed orders, revenue, active users, catalog
  counts, low-stock clothes, recent orders, ML health.
- Analytics: eight interactive Chart.js charts from MySQL user/order data.
- Product management: search/filter including inactive items, add/edit clothes,
  upload or link images, adjust stock, hide/show items. Catalog changes trigger
  an ML recommender reload.
- Churn monitoring: sends the 8-feature vectors to `/predict-churn` and renders
  probabilities with High/Medium/Low risk badges; shows unavailable state when
  ML is down.
- Model metrics: displays churn/recommender metrics and service health.

## 9. Reviews and product images

**Verified reviews.** A review is allowed only when the user is logged in, has
a `COMPLETED` order containing that exact `product_id`, and has not already
reviewed it (one review per user/product). Reviews are stored in the Mongo
`reviews` collection and the product's `rating`/`rating_count` are recalculated.
On product pages, customers who are not eligible see an explanatory message;
order history/detail provide direct links to the review form (`#write-review`).

**Product images.** In the admin add/edit forms an admin can upload an image
file or provide a direct image URL (upload wins). Uploads are saved under
`MEDIA_ROOT/products/` (`MEDIA_URL = /media/`) and served by Django while
`DEBUG=True`. The edit form shows a preview and a "Remove current image"
checkbox. The stored `image_url` is used by product cards and detail pages.

## 10. Useful commands

```bash
python manage.py check                       # validate project config
python manage.py makemigrations              # create migrations for model changes
python manage.py migrate                     # apply migrations
python manage.py seed_data                   # seed demo data
python manage.py createsuperuser             # create admin user
python manage.py collectstatic --noinput     # gather static files for deployment

# Verify integrations from the shell
python manage.py shell -c "from catalog import services; print(services.catalog_counts())"
python manage.py shell -c "from ml_integration import client; print(client.health())"
```

## 11. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `Can't connect to MySQL server` | MySQL not running or `.env` credentials wrong; check `sudo systemctl status mysql`. |
| All pages say "catalog unavailable" | MongoDB not running or `MONGODB_URI` wrong. |
| `No module named django` | Activate the venv or use `.venv/bin/python manage.py ...`. |
| `DisallowedHost` | Add your host to `DJANGO_ALLOWED_HOSTS` in `.env` (defaults: `127.0.0.1,localhost`). |
| Reviews badge always FALLBACK | ML service off, or its returned IDs are not real Mongo `_id` strings. |
| Churn page shows "Unavailable" | ML service down or `churn_model.joblib` missing in `ml-service/models/`. |
| Uploaded images don't display | Run with `DEBUG=True`, or configure media serving in production. |
| Port 8000 in use | `python manage.py runserver 8002`. |


## 12. Notes

- `analytics/` is installed but not wired to any URL; user analytics live in
  `admin_portal` (`/portal/analytics/`).
- The ML service is optional for local development; the storefront is fully
  usable without it.
- Do not commit `.env`, `media/`, `__pycache__/`, or virtualenv files — see the
  repository `.gitignore`.
