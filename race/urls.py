from django.contrib.auth.views import LogoutView
from django.urls import path
from django.views.decorators.cache import never_cache
from . import views

urlpatterns = [
    path("", views.workspaces, name="workspaces"),
    path("login/", never_cache(views.SignIn.as_view()), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("health/", views.health, name="health"),
    path("workspaces/<uuid:workspace_id>/", views.dashboard, name="dashboard"),
    path("workspaces/<uuid:workspace_id>/board/", views.board, name="board"),
    path("workspaces/<uuid:workspace_id>/state/", views.state, name="state"),
    path("workspaces/<uuid:workspace_id>/timing/", views.timing, name="timing"),
    path("workspaces/<uuid:workspace_id>/restart/", views.restart, name="restart"),
    path("workspaces/<uuid:workspace_id>/invite/", views.invite, name="invite"),
    path("join/<str:token>/", views.accept, name="accept"),
]
