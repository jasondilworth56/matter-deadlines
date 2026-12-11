from rest_framework.pagination import CursorPagination


class CreatedAtCursorPagination(CursorPagination):
    """Cursor pagination, newest first. A view sets `ordering` when it has no `created_at`."""

    ordering = "-created_at"
    page_size = 50
