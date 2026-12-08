SOCIALS = [
    ("youtube", "YouTube"),
    ("x", "X"),
    ("instagram", "Instagram"),
    ("tiktok", "TikTok"),
    ("facebook", "Facebook"),
    ("linkedin", "LinkedIn"),
]


def social_links(settings):
    return [{"key": key, "label": label, "url": getattr(settings, f"social_{key}", "") or ""} for key, label in SOCIALS]
