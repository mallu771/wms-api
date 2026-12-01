from django.db import migrations

# Values are written out here so this migration never changes if application code does.
COLUMNS = "ABCDE"
ROWS = range(1, 6)


def create_locations(apps, schema_editor):
    Location = apps.get_model("warehouse", "Location")
    Location.objects.bulk_create(
        Location(code=f"{c}{r}", column=c, row=r, is_transfer=(c == "A" and r == 1))
        for r in ROWS
        for c in COLUMNS
    )


def remove_locations(apps, schema_editor):
    apps.get_model("warehouse", "Location").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]
    operations = [migrations.RunPython(create_locations, remove_locations)]
