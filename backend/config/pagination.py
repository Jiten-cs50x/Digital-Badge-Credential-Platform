from rest_framework.pagination import PageNumberPagination


class StandardPageNumberPagination(PageNumberPagination):
    """Consistent page-number pagination for collection endpoints."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
