from django.db import migrations, models

SEED = [("chair", "Chairperson"), ("elective", "Elective members"), ("selected", "Selected members"), ("volunteer", "Volunteers")]


def seed(apps, schema_editor):
    TeamGroup = apps.get_model("society", "TeamGroup")
    for i, (key, label) in enumerate(SEED):
        TeamGroup.objects.get_or_create(key=key, defaults={"label": label, "position": i})


class Migration(migrations.Migration):

    dependencies = [
        ("society", "0007_mediaasset_link_url"),
    ]

    operations = [
        migrations.CreateModel(
            name="TeamGroup",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(max_length=24, unique=True)),
                ("label", models.CharField(max_length=60)),
                ("intro", models.CharField(blank=True, max_length=200)),
                ("position", models.PositiveSmallIntegerField(default=0)),
            ],
            options={"ordering": ["position", "id"]},
        ),
        migrations.AlterField(model_name="teammember", name="group", field=models.CharField(max_length=24)),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
