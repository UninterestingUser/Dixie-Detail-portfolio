from django.contrib import admin
from django.urls import include, path, re_path

from core import views
from dixie.admin import register_all
from publicapi import pay

register_all(admin.site)

urlpatterns = [
    path("health", views.health),
    # The public API (docs/reference/public-api.md).
    path("api/public/v1/", include("publicapi.urls")),
    # The short pay link (decision 0144): exactly /pay/ and its code.
    re_path(r"^pay/(?P<code>[23456789ABCDEFGHJKMNPQRSTVWXYZ]{8})$", pay.pay, name="pay-link"),
    # Superusers only (decision 0046).
    path("admin/", admin.site.urls),
    path("", include("control.urls")),
]
