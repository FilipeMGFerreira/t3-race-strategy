"""The app's language. English is the default. A cookie remembers Portuguese for one browser.

Templates and scripts stay in English. For Portuguese, the middleware adds translate.js to each page,
which replaces every text as it appears using assets/pt.json. Text without an entry stays in English.
"""
import hashlib
import json
from pathlib import Path

from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils import translation
from django.utils.cache import patch_vary_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

COOKIE = "t3_language"
LANGUAGES = ("en", "pt")
ASSETS = Path(__file__).resolve().parent / "assets"
CATALOG = json.loads((ASSETS / "pt.json").read_text(encoding="utf-8"))
SCRIPT = ("window.t3Catalog=" + json.dumps(CATALOG, ensure_ascii=False, separators=(",", ":")) + ";\n"
          + (ASSETS / "translate.js").read_text(encoding="utf-8")).encode()
VERSION = hashlib.sha256(SCRIPT).hexdigest()[:12]


def language_of(request):
    chosen = request.COOKIES.get(COOKIE)
    return chosen if chosen in LANGUAGES else "en"


class LanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        language = language_of(request)
        # Also gives Django's own form messages in the chosen language.
        with translation.override(language):
            response = self.get_response(request)
        if response.streaming or not response.get("Content-Type", "").startswith("text/html"):
            return response
        patch_vary_headers(response, ["Cookie"])
        page = response.content
        if language == "pt" and b'<html lang="en"' in page[:200]:
            page = page.replace(b'<html lang="en"', b'<html lang="pt"', 1)
            # Right after the charset, so the observer is ready before the first text.
            at = page.find(b">", page.find(b"<meta charset")) + 1
            script = f'<script src="{reverse("language_script")}?v={VERSION}"></script>'.encode()
            response.content = page[:at] + script + page[at:]
        return response


@require_POST
def set_language(request):
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        target = "/"
    response = HttpResponseRedirect(target)
    chosen = request.POST.get("language")
    if chosen in LANGUAGES:
        response.set_cookie(COOKIE, chosen, max_age=365 * 24 * 3600, samesite="Lax", httponly=True,
                            secure=request.is_secure())
    return response


def language_script(request):
    response = HttpResponse(SCRIPT, content_type="text/javascript; charset=utf-8")
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response
