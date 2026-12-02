from django.urls import path

from . import views

app_name = "sls"

urlpatterns = [path("import/", views.hochladen, name="hochladen")]
