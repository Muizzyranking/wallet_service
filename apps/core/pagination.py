from typing import Any

from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.http import HttpRequest

from apps.core.exceptions import APIException


def paginate(
    request: HttpRequest,
    queryset,
    *,
    default_page_size: int = 20,
    max_page_size: int = 100,
) -> tuple[list[Any], dict[str, Any]]:
    """Paginate a queryset using ``page`` and ``page_size`` query params."""

    try:
        page_number = int(request.GET.get("page", 1))
        page_size = int(request.GET.get("page_size", default_page_size))
    except (TypeError, ValueError) as exc:
        raise APIException("page and page_size must be integers", 400) from exc

    if page_number < 1:
        raise APIException("page must be at least 1", 400)
    if page_size < 1:
        raise APIException("page_size must be at least 1", 400)
    page_size = min(page_size, max_page_size)

    paginator = Paginator(queryset, page_size)
    try:
        page = paginator.page(page_number)
    except PageNotAnInteger as exc:
        raise APIException("page must be an integer", 400) from exc
    except EmptyPage as exc:
        raise APIException("page is out of range", 400) from exc

    meta = {
        "page": page.number,
        "page_size": page_size,
        "total": paginator.count,
        "total_pages": paginator.num_pages,
        "has_next": page.has_next(),
        "has_previous": page.has_previous(),
    }
    return list(page.object_list), meta
