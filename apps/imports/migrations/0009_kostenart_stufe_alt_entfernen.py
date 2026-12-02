from django.db import migrations


class Migration(migrations.Migration):
    """Schritt 3 von 3: alten Textwert entfernen."""

    dependencies = [
        ("imports", "0008_kostenart_stufe_uebernehmen"),
    ]

    operations = [
        migrations.RemoveField(model_name="kostenart", name="stufe_alt"),
    ]
