import json
from pathlib import Path

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

SNAPSHOT_PATH = Path(__file__).resolve().parent.parent / "data" / "bank-holidays.json"


def load_bank_holiday_snapshot(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Load the bundled GOV.UK snapshot, so the calendar works before the first sync."""
    bank_holiday_model = apps.get_model("calendars", "BankHoliday")
    snapshot = json.loads(SNAPSHOT_PATH.read_text())
    bank_holiday_model.objects.bulk_create(
        [
            bank_holiday_model(division=division, date=event["date"], title=event["title"])
            for division, calendar in snapshot.items()
            for event in calendar["events"]
        ],
        ignore_conflicts=True,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("calendars", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(load_bank_holiday_snapshot, migrations.RunPython.noop),
    ]
