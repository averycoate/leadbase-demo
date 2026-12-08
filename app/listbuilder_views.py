import json
import re
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import Property, SavedSearch
from .popularity import rank, record
from .property_filters import (
    active_filter_params,
    apply_property_filters,
    property_model_fields,
    sort_field_groups,
    sortable_fields,
)
from .ratelimit import over_limit
from .settings_views import preferred_page_size
from .views import EXPORT_ROW_LIMIT, property_csv_response

MAP_PIN_LIMIT = 2000
LISTBUILDER_PAGES_PER_HOUR = 400


@login_required(login_url="login")
def listbuilder_map(request):
    """Build a List's map: a pin for each matching property (up to MAP_PIN_LIMIT), as JSON."""
    if over_limit(f"listbuildermap:{request.user.pk}", LISTBUILDER_PAGES_PER_HOUR):
        return JsonResponse({"ok": True, "pins": [], "searched": False})
    properties, searched, _warnings = listbuilder_results(
        request, request.GET.copy(), count=False
    )  # the page already counted it
    if not searched:
        return JsonResponse({"ok": True, "pins": [], "searched": False})
    rows = list(
        properties.exclude(latitude__isnull=True).values(
            "id", "latitude", "longitude", "address", "city", "price", "estimated_value"
        )[:MAP_PIN_LIMIT]
    )

    record(request, [row["id"] for row in rows])  # search popularity: counted, never shown per person
    pins = [
        {
            "id": row["id"],
            "lat": row["latitude"],
            "lng": row["longitude"],
            "address": row["address"],
            "city": row["city"],
            "price": float(row["price"] or row["estimated_value"] or 0),
            "url": reverse("propertydetail", args=[row["id"]]),
        }
        for row in rows
    ]
    return JsonResponse({"ok": True, "pins": pins, "searched": True, "capped": len(rows) >= MAP_PIN_LIMIT})


@login_required(login_url="login")
def export_listbuilder_results(request):
    """Build a List's Export CSV: every matching result (up to EXPORT_ROW_LIMIT), or just one page."""
    params = request.GET.copy()
    scope = params.pop("scope", ["all"])[0]
    properties, searched, _warnings = listbuilder_results(request, params)
    if scope == "page":
        try:
            size = int(params.get("page_size") or 50)
            page = max(1, int(params.get("page") or 1))
        except ValueError:
            size, page = 50, 1
        properties = properties[(page - 1) * size : page * size]
    else:
        properties = properties[:EXPORT_ROW_LIMIT]
    return property_csv_response(properties, f"leadbase-results-{timezone.localdate().isoformat()}")


@login_required(login_url="login")
def save_search(request):
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required."}, status=405)
    try:
        payload = json.loads(request.body or "{}")
        name = str(payload.get("name", "")).strip()
        filters = payload.get("filters", {})
        if not name:
            return JsonResponse({"ok": False, "error": "Enter a name for this search."}, status=400)
        if len(name) > 120:
            return JsonResponse({"ok": False, "error": "Search names must be 120 characters or fewer."}, status=400)
        if not isinstance(filters, dict):
            return JsonResponse({"ok": False, "error": "Invalid search filters."}, status=400)
    except (json.JSONDecodeError, TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Invalid request."}, status=400)
    filters = {str(k): v for k, v in filters.items() if k not in ("page", "csrfmiddlewaretoken")}
    saved, created = SavedSearch.objects.update_or_create(user=request.user, name=name, defaults={"filters": filters})
    return JsonResponse(
        {
            "ok": True,
            "created": created,
            "name": saved.name,
            "id": saved.id,
            "load_url": reverse("loadsavedsearch", args=[saved.id]),
        }
    )


@login_required(login_url="login")
def rename_saved_search(request, search_id):
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required."}, status=405)
    saved_search = get_object_or_404(SavedSearch, id=search_id, user=request.user)
    name = re.sub(r"\s+", " ", request.POST.get("name", "")).strip()
    if not name or len(name) > 120:
        return JsonResponse({"ok": False, "error": "Names need 1 to 120 characters."}, status=400)
    if SavedSearch.objects.filter(user=saved_search.user, name=name).exclude(id=saved_search.id).exists():
        return JsonResponse({"ok": False, "error": "You already have a saved search with that name."}, status=400)
    saved_search.name = name
    saved_search.save(update_fields=["name", "updated_at"])
    return JsonResponse({"ok": True, "name": name})


@login_required(login_url="login")
def load_saved_search(request, search_id):
    saved_search = get_object_or_404(SavedSearch, id=search_id, user=request.user)
    params = saved_search.filters or {}
    # Saved searches contain query-string values: one value, or a list for the
    # checkbox filters (e.g. two property types). Pagination is dropped so the
    # restored search starts on page one.
    clean_params = []
    for key, value in params.items():
        if key == "page":
            continue
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, (str, int, float, bool)):
                clean_params.append((str(key), str(item)))
    query_string = urlencode(clean_params)
    url = reverse("listbuilder")
    return redirect(f"{url}?{query_string}" if query_string else url)


@login_required(login_url="login")
def delete_saved_search(request, search_id):
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required."}, status=405)
    saved_search = get_object_or_404(SavedSearch, id=search_id, user=request.user)
    saved_search.delete()
    return JsonResponse({"ok": True})


def listbuilder_results(request, params, count=True):
    """Build a List's search: (properties, searched, warnings) for these query-string `params`.
    Shared by the page, the map and Export CSV."""
    properties = Property.objects.none()

    warnings = []

    active_filters = active_filter_params(params)

    searched = bool(active_filters or params.get("custom_value", "").strip())

    # Never show the whole database until the user submits a real filter.

    # A quiet speed limit so nobody can page through the whole database to copy it.
    if (
        searched
        and count
        and request.user.is_authenticated
        and over_limit(f"listbuilder:{request.user.pk}", LISTBUILDER_PAGES_PER_HOUR)
    ):
        request.listbuilder_paused = True
        return Property.objects.none(), False, warnings

    if searched:
        properties = Property.objects.public()

        applied_filter = False

        model_fields = property_model_fields()
        properties, applied_filter, filter_warnings = apply_property_filters(properties, params, request.user)
        warnings.extend(filter_warnings)

        # Sort using actual fields on the Property model. Keep null values at
        # the bottom so missing property data does not make sorting appear broken.
        sort_by = params.get("sort_by", "newest").strip() or "newest"
        sort_direction = params.get("sort_direction", "descending").strip().lower() or "descending"

        sort_fields = {
            "newest": "created_at",
            "price": "price",
            "value": "estimated_value",
            "equity": "equity",
            "year_built": "year_built",
            "square_feet": "square_feet",
            "sale_date": "last_sale_date",
        }
        # Plus every other number and date field, by its own name ("More fields").
        for name in sortable_fields():
            sort_fields.setdefault(name, name)

        if sort_direction not in {"ascending", "descending"}:
            warnings.append("Invalid sort direction; using descending order.")
            sort_direction = "descending"

        sort_field = sort_fields.get(sort_by)
        if sort_by == "least_searched":  # Search popularity: Under the radar first
            properties = properties.order_by(
                rank().desc() if sort_direction == "most" else rank().asc(), "-created_at", "-id"
            )
        elif sort_field and sort_field in model_fields:
            if sort_by == "newest":
                properties = properties.order_by("-created_at", "-id")
            elif sort_direction == "ascending":
                properties = properties.order_by(F(sort_field).asc(nulls_last=True), "id")
            else:
                properties = properties.order_by(F(sort_field).desc(nulls_last=True), "id")
        else:
            if sort_by not in sort_fields:
                warnings.append(f"Sorting by {sort_by.replace('_', ' ')} is not supported.")
            else:
                warnings.append(
                    f"Cannot sort by {sort_by.replace('_', ' ')} because that field is not available on Property."
                )
            properties = properties.order_by("-created_at", "-id")

        result_limit = params.get("result_limit", "").strip()

        if result_limit:
            try:
                limit = int(result_limit)

                if limit < 1:
                    raise ValueError

                properties = properties[: min(limit, 500)]

            except (ValueError, TypeError):
                warnings.append("Result limit must be a positive whole number.")

        if not applied_filter:
            properties = Property.objects.none()

    return properties, searched, warnings


# Build a List's Sort By: the named options plus every other number/date field.
LISTBUILDER_EXTRA_SORT_GROUPS = sort_field_groups(
    exclude={"price", "estimated_value", "equity", "year_built", "square_feet", "last_sale_date"}
)


@login_required(login_url="login")
def listbuilder(request):
    """

    Filter Property records using the controls in listbuilder.html.

    """

    filters = request.GET.dict()
    properties, searched, warnings = listbuilder_results(request, request.GET)

    # Backend pagination: only the current page's records are sent to the template.
    allowed_page_sizes = {10, 50, 100, 250}
    try:
        page_size = int(request.GET.get("page_size") or preferred_page_size(request.user, (10, 50, 100, 250), 50))
    except (TypeError, ValueError):
        page_size = 50
    if page_size not in allowed_page_sizes:
        page_size = 50

    paginator = Paginator(properties, page_size)
    page_number = request.GET.get("page", 1)
    try:
        page_obj = paginator.page(page_number)
    except (PageNotAnInteger, EmptyPage):
        page_obj = paginator.page(1 if not str(page_number).isdigit() else paginator.num_pages or 1)

    # Keep all current filters/sorting/page size when the user changes pages.
    query_params = request.GET.copy()
    query_params.pop("page", None)
    pagination_query = query_params.urlencode()

    if searched:
        from .popularity import run_daily

        run_daily()  # once a day; a scheduler can run it too: manage.py daily_cleanup
        record(request, [item.id for item in page_obj.object_list])

    return render(
        request,
        "app/listbuilder.html",
        {
            "sort_field_groups": LISTBUILDER_EXTRA_SORT_GROUPS,
            "properties": page_obj.object_list,
            "page_obj": page_obj,
            "paginator": paginator,
            "page_size": page_size,
            "pagination_query": pagination_query,
            "listbuilder_paused": getattr(request, "listbuilder_paused", False),
            "filters": filters,
            "warnings": warnings,
            "searched": searched,
            "saved_searches": SavedSearch.objects.filter(user=request.user).order_by("name"),
            "export_limit": EXPORT_ROW_LIMIT,
            "current_query": request.GET.urlencode(),
            "google_maps_key": settings.GOOGLE_MAPS_API_KEY,
            "google_maps_map_id": settings.GOOGLE_MAPS_MAP_ID,
            "carto_key": settings.CARTO_API_KEY,
        },
    )
