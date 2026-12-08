"""Connection to Claude for AI help, with a built-in test mode."""

import base64
import json
import logging

from django.conf import settings

from .ratelimit import over_limit

logger = logging.getLogger(__name__)

FAST = "claude-haiku-5-5"
CAREFUL = "claude-sonnet-5-5"  # better judgment, for money decisions and advice

FEATURE_MODELS = {
    "filters": FAST,  # Build a List: describe what you want in plain words
    "repairs": CAREFUL,  # repair estimate from photos / a description
    "deal": CAREFUL,  # explain a deal in plain English
}
FAST_EFFORT = "low"
CAREFUL_EFFORT = "medium"
TEST_MODE_NOTE = "Test mode: the AI isn't connected yet, so this is a simple built-in answer."
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}


class AIError(Exception):
    """Something went wrong; str(error) is safe to show the person."""


def enabled():
    return bool(getattr(settings, "ANTHROPIC_API_KEY", ""))


def image_block(data, filename):
    """An uploaded photo as something Claude can look at."""
    extension = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if extension not in IMAGE_TYPES:
        raise AIError("Photos can be JPG, PNG, WebP or GIF.")
    if len(data) > MAX_IMAGE_BYTES:
        raise AIError("That photo is too big for the AI (5 MB max).")
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": IMAGE_TYPES[extension],
            "data": base64.standard_b64encode(data).decode("ascii"),
        },
    }


def _client():
    import anthropic

    return anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, max_retries=2, timeout=60.0)


def ask(feature, system, prompt, schema=None, images=(), max_tokens=4000, history=(), cache=False):
    """Ask Claude. Returns the parsed JSON (when `schema` is given) or the text. Raises AIError.

    history: earlier turns, oldest first. cache: cache the long system prompt."""
    import anthropic

    model = FEATURE_MODELS[feature]
    content = list(images) + [{"type": "text", "text": prompt}]
    output_config = {"effort": FAST_EFFORT if model == FAST else CAREFUL_EFFORT}
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    if cache:
        system = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    request = dict(
        model=model,
        max_tokens=max_tokens,
        system=system,
        output_config=output_config,
        messages=list(history) + [{"role": "user", "content": content}],
    )
    try:
        client = _client()
        if model == CAREFUL:
            # If Sonnet declines a request by mistake, Anthropic retries it on another model.
            response = client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **request
            )
        else:
            response = client.messages.create(**request)
    except anthropic.AuthenticationError:
        logger.error("AI: the Anthropic API key was rejected")
        raise AIError("The AI isn't set up right (the API key was rejected). Tell the site owner.")
    except anthropic.PermissionDeniedError:
        raise AIError("The AI account can't use this right now (check the Anthropic account's credit).")
    except anthropic.RateLimitError:
        raise AIError("The AI is busy right now. Try again in a minute.")
    except anthropic.BadRequestError as error:
        logger.error("AI: bad request for %s: %s", feature, error)
        raise AIError("The AI couldn't handle that request. Try shorter text or a smaller photo.")
    except anthropic.APIStatusError as error:
        logger.error("AI: %s error for %s", error.status_code, feature)
        raise AIError("The AI service had a problem. Try again in a minute.")
    except anthropic.APIConnectionError:
        raise AIError("Couldn't reach the AI service. Check the internet connection and try again.")
    if response.stop_reason == "refusal":
        raise AIError("The AI couldn't help with that one. Try wording it differently.")
    if response.stop_reason == "max_tokens":
        raise AIError("The AI's answer was too long. Try asking for less at once.")
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not schema:
        return text
    try:
        return json.loads(text)
    except ValueError:
        logger.error("AI: %s returned something that isn't JSON", feature)
        raise AIError("The AI gave an answer we couldn't read. Try again.")


def run(
    request,
    feature,
    system,
    prompt,
    fallback,
    schema=None,
    images=(),
    max_tokens=4000,
    history=(),
    cache=False,
):
    """One AI answer for a person: Claude when connected, else `fallback()`.

    Returns (answer, test_mode). Raises AIError with a message for the person."""
    if not enabled():
        return fallback(), True
    if over_limit(f"ai:{request.user.pk}", AI_ANSWERS_PER_HOUR):
        raise AIError("That's a lot of AI answers for one hour. Try again a little later.")
    try:
        answer = ask(
            feature, system, prompt, schema=schema, images=images, max_tokens=max_tokens, history=history, cache=cache
        )
    except AIError as error:
        raise AIError(_repeat_failure_message(request, str(error)))
    return answer, False


AI_ANSWERS_PER_HOUR = 60
REPEAT_FAILURE_WINDOW = 10 * 60  # seconds
REPEAT_FAILURE_MESSAGE = "The AI is having trouble right now. Please try again later."


def _repeat_failure_message(request, message):
    """The first failure shows its own message; another one soon after (same person) says to try later instead,
    so nobody is told to shorten their text over and over (also covers the AI account's spending limit)."""
    from django.core.cache import cache

    requester = getattr(getattr(request, "user", None), "pk", None) or request.META.get("REMOTE_ADDR", "")
    key = f"ai-fail:{requester}"
    count = cache.get(key, 0) + 1
    cache.set(key, count, REPEAT_FAILURE_WINDOW)
    return REPEAT_FAILURE_MESSAGE if count >= 2 else message
