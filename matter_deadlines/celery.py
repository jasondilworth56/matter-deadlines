import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "matter_deadlines.settings")

app = Celery("matter_deadlines")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
