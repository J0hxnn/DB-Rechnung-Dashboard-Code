"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import include, path

from apps.accounts.views import (
    DatenschutzView,
    PasswortAendernView,
    PasswortVergessenView,
    SiteLoginView,
    admin_anmeldung,
)
from apps.imports.views_aenderungen import aenderungen

urlpatterns = [
    path("login/", SiteLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(next_page="login"), name="logout"),
    path("passwort/", PasswortAendernView.as_view(), name="passwort_aendern"),
    path(
        "passwort-vergessen/",
        PasswortVergessenView.as_view(),
        name="passwort_vergessen",
    ),
    path("datenschutz/", DatenschutzView.as_view(), name="datenschutz"),
    path("", include("apps.reports.urls")),
    # Die Admin (Stammdatenpflege durch Superuser) hat keine eigene Login-Tür: /admin/login/ führt auf
    # unsere Anmeldung mit Brute-Force-Schutz, Protokoll und einheitlichen Antworten.
    path("admin/login/", admin_anmeldung, name="admin_anmeldung"),
    path("admin/", admin.site.urls),
    path("aenderungen/", aenderungen, name="aenderungen"),
    path("import/", include("apps.imports.urls")),
    path("", include("apps.imports.perioden_urls")),
    path("pflege/", include("apps.pflege.urls")),
    path("ads/", include("apps.ads.urls")),
    path("provision/", include("apps.provision.urls")),
    path("sls/", include("apps.sls.urls")),
]
