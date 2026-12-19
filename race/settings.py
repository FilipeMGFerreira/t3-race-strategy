import os
from pathlib import Path
import dj_database_url

BASE = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("T3_DEV") == "1"
SECRET_KEY = "local-development-only" if DEBUG else os.environ["SECRET_KEY"]
ALLOWED_HOSTS = ["localhost", "127.0.0.1"] if DEBUG else [
    host.strip() for host in os.environ.get(
        "T3_ALLOWED_HOSTS", os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
    ).split(",") if host.strip()
]
CSRF_TRUSTED_ORIGINS = [] if DEBUG else ["https://" + host for host in ALLOWED_HOSTS]
DATABASES = {"default": dj_database_url.parse(
    os.environ.get("DATABASE_URL", f"sqlite:///{BASE / 'local.sqlite3'}") if DEBUG else os.environ["DATABASE_URL"],
    conn_max_age=0 if DEBUG else 60,
)}
ROOT_URLCONF = "race.urls"
WSGI_APPLICATION = "race.wsgi.application"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "race"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "race.language.LanguageMiddleware",
]
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "race.context.home_menu",
    ]},
}]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS":{"min_length":12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "workspaces"
LOGOUT_REDIRECT_URL = "login"
USE_TZ = True
SESSION_COOKIE_AGE = 36 * 3600
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 0 if DEBUG else 3600
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
DATA_UPLOAD_MAX_MEMORY_SIZE = 2_000_000
MEDIA_ROOT = BASE / "media"
MEDIA_URL = "/media/"
if os.getenv("RENDER") == "true":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
