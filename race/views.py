import hashlib
import json
import secrets
from datetime import timedelta

from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.views import LoginView
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import Http404, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .forms import InvitationForm, WorkspaceForm
from .models import Invitation, Membership, Section, SignInWindow, Workspace
from .replay import PortimaoReplay
from .settings import BASE
from .shanghai import shanghai_snapshot

SHARED = frozenset({
    "portimao-team-number-v1", "portimao-24h-plan-v1", "portimao-248-actual-overrides-v1",
    "portimao-248-ballast-v1", "portimao-alternative-plan-v1",
    "portimao-tracker-event-v1", "portimao-248-pit-box-to-exit",
})
DASHBOARD = (BASE / "race/assets/dashboard.html").read_text(encoding="utf-8")  # dashboard polish
STORAGE_SCRIPT = (BASE / "race/assets/storage.js").read_text(encoding="utf-8")
PROPOSAL_SCRIPT = (BASE / "race/assets/proposal.js").read_text(encoding="utf-8")  # pit stop counts
BOARD_SCRIPT = (BASE / "race/assets/board.js").read_text(encoding="utf-8")  # standings gap
REPLAY = PortimaoReplay()


class SignIn(LoginView):
    template_name = "race/login.html"

    def post(self, request, *args, **kwargs):
        now = timezone.now()
        key = salted_hmac("sign-in", request.POST.get("username", "").casefold()[:150],
                          algorithm="sha256").hexdigest()
        window, _ = SignInWindow.objects.get_or_create(key=key)
        SignInWindow.objects.filter(key=key, started_at__lt=now-timedelta(minutes=2)).update(
            started_at=now, attempts=0
        )
        reserved = SignInWindow.objects.filter(key=key, attempts__lt=15).update(attempts=F("attempts")+1)
        if not reserved:
            return render(request, self.template_name, {
                "form": self.get_form(), "error": "Too many sign-in attempts. Try again in two minutes.",
            }, status=429)
        response = super().post(request, *args, **kwargs)
        if request.user.is_authenticated:
            window.delete()
        return response


def membership(request, workspace_id):
    return get_object_or_404(
        Membership.objects.select_related("workspace"), user=request.user, workspace_id=workspace_id
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def workspaces(request):
    form = WorkspaceForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            space = form.save()
            Membership.objects.create(workspace=space, user=request.user, role=Membership.Role.OWNER)
            Section.objects.create(workspace=space, key="portimao-team-number-v1",
                                   value=str(space.car_number), updated_by=request.user)
        return redirect("dashboard", workspace_id=space.pk)
    memberships = Membership.objects.filter(user=request.user).select_related("workspace").order_by("workspace__name")
    return render(request, "race/workspaces.html", {"memberships": memberships, "form": form})


def workspace_sections(workspace_id):
    return {section.key: {
        "value": section.value, "revision": section.revision,
        "editor": section.updated_by.get_username() if section.updated_by else "",
    } for section in Section.objects.filter(workspace_id=workspace_id).select_related("updated_by")}


@login_required
@never_cache
def dashboard(request, workspace_id):
    member = membership(request, workspace_id)
    space = member.workspace
    boot = dict(
        id=str(space.id), user=request.user.pk, role=member.role, name=space.name,
        epoch=space.started_at.isoformat(),
        stateUrl=reverse("state", args=[space.pk]), timingUrl=reverse("timing", args=[space.pk]),
        csrf=get_token(request), sections=workspace_sections(space.pk),
        source=dict(mode=space.source, label=space.get_source_display()),
    )
    if space.source == Workspace.Source.SHANGHAI:
        boot["source"]["viewer"] = "https://livetiming.getraceresults.com/demo#screen-results"
    # Escape markup before embedding user-controlled values in an inline script.
    serialized = json.dumps(boot).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    script = f"<script>window.t3Workspace={serialized};\n{STORAGE_SCRIPT}</script>"
    return HttpResponse(DASHBOARD.replace("<title>", script + "<title>", 1))


@login_required
@never_cache
def board(request, workspace_id):
    member = membership(request, workspace_id)
    space = member.workspace
    boot = dict(
        id=str(space.id), name=space.name, role=member.role, source=space.source,
        car=space.car_number,
        timingUrl=reverse("timing", args=[space.pk]), stateUrl=reverse("state", args=[space.pk]),
        dashboardUrl=reverse("dashboard", args=[space.pk]),
    )
    serialized = json.dumps(boot).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return render(request, "race/board.html", {
        "boot": serialized, "proposal": PROPOSAL_SCRIPT, "board_script": BOARD_SCRIPT,
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def state(request, workspace_id):
    member = membership(request, workspace_id)
    if request.method == "GET":
        return JsonResponse({"sections": workspace_sections(workspace_id),
                             "epoch": member.workspace.started_at.isoformat()})
    if member.role == Membership.Role.VIEWER:
        return JsonResponse({"error": "Viewer access is read-only."}, status=403)
    try:
        body = json.loads(request.body)
        key, value, revision = body["key"], body["value"], body["revision"]
        if (key not in SHARED or not isinstance(value, str) or len(value) > 200_000
                or type(revision) is not int or revision < 0):
            raise ValueError
        if key.endswith("plan-v1") or key.endswith("overrides-v1") or key.endswith("ballast-v1"):
            if not isinstance(json.loads(value), dict):
                raise ValueError
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"error": "Invalid workspace data."}, status=400)
    if revision == 0:
        try:
            with transaction.atomic():
                Section.objects.create(workspace_id=workspace_id, key=key, value=value, updated_by=request.user)
            return JsonResponse({"revision": 1})
        except IntegrityError:
            pass
    elif Section.objects.filter(workspace_id=workspace_id, key=key, revision=revision).update(
        value=value, updated_by=request.user, updated_at=timezone.now(), revision=F("revision")+1
    ):
        return JsonResponse({"revision": revision+1})
    return JsonResponse({"error": "Another engineer saved this section first."}, status=409)


@login_required
@never_cache
def timing(request, workspace_id):
    space = membership(request, workspace_id).workspace
    if space.source == Workspace.Source.SHANGHAI:
        return JsonResponse(shanghai_snapshot())
    if space.source != Workspace.Source.REPLAY:
        raise Http404
    age = max(0, (timezone.now()-space.started_at).total_seconds())
    snapshot = REPLAY.snapshot(age=age)
    snapshot["session"] = f"{space.pk}:{space.started_at.isoformat()}:{snapshot['session']}"
    return JsonResponse(snapshot)


@login_required
@require_POST
def restart(request, workspace_id):
    member = membership(request, workspace_id)
    if member.role != Membership.Role.OWNER or member.workspace.source != Workspace.Source.REPLAY:
        raise Http404
    Workspace.objects.filter(pk=workspace_id).update(started_at=timezone.now())
    return redirect("dashboard", workspace_id=workspace_id)


def invite_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def invite(request, workspace_id):
    member = membership(request, workspace_id)
    if member.role != Membership.Role.OWNER:
        raise Http404
    form = InvitationForm(request.POST if request.method == "POST" else None)
    link = None
    if request.method == "POST" and form.is_valid():
        token = secrets.token_urlsafe(32)
        Invitation.objects.create(workspace=member.workspace, digest=invite_digest(token),
                                  role=form.cleaned_data["role"], expires_at=timezone.now()+timedelta(days=2))
        link = request.build_absolute_uri(reverse("accept", args=[token]))
    return render(request, "race/invite.html", {"form": form, "link": link, "space": member.workspace})


@never_cache
@require_http_methods(["GET", "POST"])
def accept(request, token):
    if len(token) != 43:
        raise Http404
    invitation = get_object_or_404(Invitation.objects.select_related("workspace"),
                                   digest=invite_digest(token), claimed_at=None, expires_at__gt=timezone.now())
    signed_in = request.user.is_authenticated
    form = None if signed_in else UserCreationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and (signed_in or form.is_valid()):
        with transaction.atomic():
            now = timezone.now()
            if not Invitation.objects.filter(pk=invitation.pk, claimed_at=None, expires_at__gt=now).update(claimed_at=now):
                raise Http404
            user = request.user if signed_in else form.save()
            Membership.objects.get_or_create(workspace=invitation.workspace, user=user, defaults={"role":invitation.role})
        if not signed_in:
            login(request, user)
        return redirect("dashboard", workspace_id=invitation.workspace_id)
    return render(request, "race/accept.html", {"invitation": invitation, "form": form})


def health(request):
    return HttpResponse("ok", content_type="text/plain")
