from rest_framework.pagination import CursorPagination


class CreatedAtCursorPagination(CursorPagination):
    """Cursor pagination, newest first."""

    ordering = "-created_at"


class SendAtCursorPagination(CursorPagination):
    """Cursor pagination in send order, for reminders."""

    ordering = "send_at"
