from collections import defaultdict
from datetime import timedelta

from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from .models import DailyJob, Property, SearchSighting

WINDOW_DAYS = 90
MIN_SEARCHERS = 5
UNDER, POPULAR = 0.10, 0.30
LEAVE_UNDER, BACK_UNDER = 0.12, 0.08
LEAVE_POPULAR = 0.26
POPULAR_MIN_PEOPLE = 3
LATELY_DAYS = 30
MAX_PER_SEARCH = 2000

UNDER_VALUES = ("", "under")
CHOICES = [
    ("under", "Under the radar"),
    ("occasional", "Seen occasionally"),
    ("popular", "Popular"),
    ("more_lately", "Searched more lately"),
]


def record(request, property_ids):
    """These properties came up for this person."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return
    ids = set(list(property_ids)[:MAX_PER_SEARCH])
    if not ids:
        return
    searcher, today = request.user.pk, timezone.localdate()
    SearchSighting.objects.bulk_create(
        [SearchSighting(property_id=pid, searcher=searcher, day=today) for pid in ids], ignore_conflicts=True
    )


def _area(county, city, state):
    county = (county or "").strip().lower()
    return (
        ("county", county, (state or "").strip().lower())
        if county
        else ("city", (city or "").strip().lower(), (state or "").strip().lower())
    )


def _category(current, share, people):
    current = current if current in ("occasional", "popular") else "under"
    if current == "popular":
        if share >= LEAVE_POPULAR and people >= POPULAR_MIN_PEOPLE:
            return "popular"
    elif share >= POPULAR and people >= POPULAR_MIN_PEOPLE:
        return "popular"
    if current == "under":
        return "under" if share < LEAVE_UNDER else "occasional"
    return "under" if share < BACK_UNDER else "occasional"


def update(today=None):
    """Recalculate every property's category. Returns how many changed."""
    today = today or timezone.localdate()
    start = today - timedelta(days=WINDOW_DAYS)
    SearchSighting.objects.filter(day__lt=start).delete()
    seen = defaultdict(set)
    area_searchers = defaultdict(set)
    area_of = {}
    for pid, searcher, county, city, state in (
        SearchSighting.objects.filter(day__gte=start)
        .values_list("property_id", "searcher", "property__county", "property__city", "property__state")
        .iterator()
    ):
        area = _area(county, city, state)
        seen[pid].add(searcher)
        area_searchers[area].add(searcher)
        area_of[pid] = area
    current = dict(
        Property.objects.filter(Q(id__in=list(seen)) | ~Q(popularity__in=UNDER_VALUES)).values_list("id", "popularity")
    )
    new = {}
    for pid, now in current.items():
        searchers = len(area_searchers.get(area_of.get(pid), ()))
        people = len(seen.get(pid, ()))
        if searchers < MIN_SEARCHERS or not people:
            new[pid] = "under"
        else:
            new[pid] = _category(now, people / searchers, people)
    changed = 0
    with transaction.atomic():
        for category in ("under", "occasional", "popular"):
            ids = [pid for pid, cat in new.items() if cat == category and (current.get(pid) or "under") != category]
            if ids:
                changed += len(ids)
                Property.objects.filter(id__in=ids).update(popularity=category)
        # Remember when each one was last Under the radar (for "Searched more lately")
        under_ids = [pid for pid, cat in new.items() if cat == "under" or (current.get(pid) or "under") == "under"]
        Property.objects.filter(id__in=under_ids).update(popularity_under_on=today)
    return changed


def run_daily():
    """Run update() once a day: from daily_cleanup, or the first Build a List search of the day."""
    today = timezone.localdate()
    job, _ = DailyJob.objects.get_or_create(name="popularity", defaults={"last_run": today - timedelta(days=1)})
    if job.last_run >= today:
        return False
    if DailyJob.objects.filter(pk=job.pk, last_run=job.last_run).update(last_run=today):  # only one request runs it
        update(today)
        return True
    return False


def filter_q(values, prefix=""):
    """Q for the "Search popularity" filter (values from CHOICES). `prefix` = "property__" for leads."""
    q = Q()
    for value in values:
        if value == "under":
            q |= Q(**{f"{prefix}popularity__in": UNDER_VALUES})
        elif value in ("occasional", "popular"):
            q |= Q(**{f"{prefix}popularity": value})
        elif value == "more_lately":
            q |= ~Q(**{f"{prefix}popularity__in": UNDER_VALUES}) & Q(
                **{f"{prefix}popularity_under_on__gte": timezone.localdate() - timedelta(days=LATELY_DAYS)}
            )
    return q


def rank(prefix=""):
    return Case(
        When(**{f"{prefix}popularity": "popular"}, then=Value(2)),
        When(**{f"{prefix}popularity": "occasional"}, then=Value(1)),
        default=Value(0),
        output_field=IntegerField(),
    )
