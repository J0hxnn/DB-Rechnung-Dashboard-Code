from django.db import migrations


def textstufen_uebernehmen(apps, schema_editor):
    """Schritt 2 von 3: Jeden alten Stufennamen als Stufe anlegen und verknüpfen.

    Die Reihenfolge folgt der Reihenfolge des Namens (alphabetisch) und das
    Bezugsobjekt wird vorläufig mit "firma" belegt; beides ist nur ein
    Platzhalter und wird mit den echten Stufen der Excel (T-002) gepflegt.
    """
    Kostenart = apps.get_model("imports", "Kostenart")
    Stufe = apps.get_model("imports", "Stufe")
    namen = sorted(
        {n.strip() for n in Kostenart.objects.exclude(stufe_alt="").values_list("stufe_alt", flat=True)}
    )
    stufen = {}
    for nummer, name in enumerate(namen, start=1):
        stufen[name] = Stufe.objects.create(name=name, reihenfolge=nummer, bezugsobjekt="firma")
    for kostenart in Kostenart.objects.exclude(stufe_alt=""):
        kostenart.stufe = stufen[kostenart.stufe_alt.strip()]
        kostenart.save(update_fields=["stufe"])


def textstufen_zurueck(apps, schema_editor):
    Kostenart = apps.get_model("imports", "Kostenart")
    for kostenart in Kostenart.objects.filter(stufe__isnull=False).select_related("stufe"):
        kostenart.stufe_alt = kostenart.stufe.name
        kostenart.save(update_fields=["stufe_alt"])


class Migration(migrations.Migration):

    dependencies = [
        ("imports", "0007_stufe_modell"),
    ]

    operations = [
        migrations.RunPython(textstufen_uebernehmen, textstufen_zurueck),
    ]
