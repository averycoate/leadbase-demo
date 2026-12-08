import json
from functools import wraps
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import ai_features
from .ai import TEST_MODE_NOTE, AIError
from .models import Property

MAX_TEXT = 4000


def ai_endpoint(view):
    """Login + POST + JSON parsing + friendly errors for an AI endpoint."""

    @login_required(login_url="login")
    @require_POST
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.content_type == "application/json":
            try:
                data = json.loads(request.body or b"{}")
            except ValueError:
                return JsonResponse({"ok": False, "error": "That request couldn't be read."}, status=400)
            if not isinstance(data, dict):
                return JsonResponse({"ok": False, "error": "That request couldn't be read."}, status=400)
        else:
            data = request.POST.dict()
        try:
            answer = view(request, data, *args, **kwargs)
        except AIError as error:
            return JsonResponse({"ok": False, "error": str(error)}, status=400)
        if isinstance(answer, JsonResponse):
            return answer
        answer.setdefault("ok", True)
        if answer.get("test_mode"):
            answer["test_note"] = TEST_MODE_NOTE
        return JsonResponse(answer)

    return wrapper


def text_from(data, key="text", required=True, limit=MAX_TEXT):
    text = str(data.get(key, "") or "").strip()[:limit]
    if required and not text:
        raise AIError("Type something first.")
    return text


@ai_endpoint
def ai_filters(request, data):
    found, params, test_mode = ai_features.filters(request, text_from(data, limit=500))
    return {
        "summary": found.get("summary") or "Everything",
        "could_not": found.get("could_not", ""),
        "url": reverse("listbuilder") + ("?" + urlencode(params) if params else ""),
        "test_mode": test_mode,
    }


@ai_endpoint
def ai_repairs(request, data):
    photos = []
    for upload in request.FILES.getlist("photos")[:4]:
        if upload.size > 5 * 1024 * 1024:
            raise AIError("Each photo can be up to 5 MB.")
        photos.append((upload.read(), upload.name))
    description = text_from(data, "description", required=not photos, limit=2000)
    prop = None
    if str(data.get("property_id", "")).isdigit():
        prop = Property.objects.visible_to([request.user]).filter(id=int(data["property_id"])).first()
    estimate, test_mode = ai_features.repair_estimate(request, description, photos, prop)
    return {**estimate, "test_mode": test_mode}


@ai_endpoint
def ai_explain_deal(request, data):
    text, test_mode = ai_features.explain_deal(request, data.get("analysis_type", "flip"), data)
    return {"text": text, "test_mode": test_mode}
