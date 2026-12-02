from django.urls import path

from . import views

app_name = "ads"

urlpatterns = [
    path("import/", views.hochladen, name="hochladen"),
    path("zuordnung/items/", views.items, name="items"),
    path("zuordnung/items/speichern/", views.items_speichern, name="items_speichern"),
    path(
        "zuordnung/items/<int:pk>/loeschen/", views.item_loeschen, name="item_loeschen"
    ),
    path("import/<int:pk>/zuordnen/", views.zuordnen, name="zuordnen"),
    path("firmenebene/", views.firmenebene, name="firmenebene"),
    path("firmenebene/buchen/", views.firmenebene_buchen, name="firmenebene_buchen"),
    path(
        "firmenebene/<int:pk>/aufheben/",
        views.firmenebene_aufheben,
        name="firmenebene_aufheben",
    ),
]
