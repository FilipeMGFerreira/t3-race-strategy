from django.urls import reverse

from .models import Workspace
from .themes import theme_css
from .views import driver_home_url, driver_membership, profile_for


def workspace_theme(request):
    match = getattr(request, "resolver_match", None)
    workspace_id = (getattr(match, "kwargs", None) or {}).get("workspace_id")
    if not workspace_id:
        return ""
    return Workspace.objects.filter(pk=workspace_id).values_list("theme", flat=True).first() or ""


def take_flash(request):
    session = getattr(request, "session", None)
    return session.pop("flash", "") if session is not None else ""


def home_menu(request):
    user = getattr(request, "user", None)
    # Called only by a page that shows it, so a background request does not use it up.
    shared = {"theme": workspace_theme(request), "theme_style": theme_css(), "flash": lambda: take_flash(request)}
    if not getattr(user, "is_authenticated", False):
        return {"home_menu": [], "home_url": reverse("workspaces"), **shared}
    match = getattr(request, "resolver_match", None)
    url_name = getattr(match, "url_name", "") or ""
    profile = profile_for(user)
    perms = profile.permissions()
    home = driver_home_url(user)
    items = []
    if perms.can_admin:
        items.append({
            "label": "Admin", "icon": "admin",
            "url": reverse("accounts"),
            "current": url_name == "accounts",
        })
    items.append({
        "label": "Workspaces", "icon": "workspaces",
        "url": reverse("workspaces") + ("?list=1" if home else ""),
        "current": url_name == "workspaces" and (not home or request.GET.get("list") == "1"),
    })
    driver = driver_menu_item(user, perms, url_name)
    if driver:
        items.append(driver)
    return {"home_menu": items, "home_url": home or reverse("workspaces"), **shared}


def driver_menu_item(user, perms, url_name):
    if not perms.can_driver_area:
        return None
    member = driver_membership(user)
    if member is None:
        return {"label": "Driver area", "icon": "driver", "url": "", "current": False}
    return {
        "label": "Driver area", "icon": "driver",
        "url": reverse("driver", args=[member.workspace_id]),
        "current": url_name == "driver",
    }
