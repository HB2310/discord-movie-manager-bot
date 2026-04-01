import re


def extract_time(text: str) -> int | None:
    """
    Parses natural speech into a number of seconds.

    Examples:
        "skip 30 seconds"       -> 30
        "go back 2 minutes"     -> 120
        "jump to 1 hour 20"     -> 4800
        "rewind 90"             -> 90
        "skip ahead"            -> None (caller uses default)
    """
    text = text.lower()
    total = 0

    hours = re.search(r'(\d+)\s*(hour|hr)s?', text)
    mins  = re.search(r'(\d+)\s*(minute|min)s?', text)
    secs  = re.search(r'(\d+)\s*(second|sec)s?', text)

    if hours:
        total += int(hours.group(1)) * 3600
    if mins:
        total += int(mins.group(1)) * 60
    if secs:
        total += int(secs.group(1))

    # Fallback: bare number with no unit, e.g. "skip 10"
    if total == 0:
        bare = re.search(r'\b(\d+)\b', text)
        if bare:
            total = int(bare.group(1))

    return total if total > 0 else None


def format_timestamp(seconds: float) -> str:
    """Converts seconds to HH:MM:SS or MM:SS string."""
    seconds = int(seconds)
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"
