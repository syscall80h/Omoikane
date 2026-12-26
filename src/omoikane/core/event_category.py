"""Categories of the events in a Plaso or RSTimeline super timeline."""

from __future__ import annotations

from enum import Enum
from functools import lru_cache


class EventCategory(str, Enum):
    EXECUTION = "execution"
    OPENING = "opening"
    WEB = "web"
    EVENT_LOG = "event_log"
    REGISTRY = "registry"


# Parsers and "parser/plugin" names, the first match counts: plugins come before
# their parser. A rule also covers the plugins below it, "*" at the end covers any
# name that starts with it. File system events have no category, since they are the
# bulk of a timeline: the others stand out.
_RULES: tuple[tuple[str, EventCategory], ...] = (
    ("prefetch", EventCategory.EXECUTION),
    ("esedb/srum", EventCategory.EXECUTION),
    ("sqlite/windows_timeline", EventCategory.EXECUTION),
    ("winreg/amcache", EventCategory.EXECUTION),
    ("winreg/appcompatcache", EventCategory.EXECUTION),
    ("winreg/bam", EventCategory.EXECUTION),
    ("winreg/explorer_programscache", EventCategory.EXECUTION),
    ("winreg/userassist", EventCategory.EXECUTION),
    ("custom_destinations", EventCategory.OPENING),
    ("lnk", EventCategory.OPENING),
    ("olecf", EventCategory.OPENING),
    ("winreg/bagmru", EventCategory.OPENING),
    ("winreg/microsoft_office_mru", EventCategory.OPENING),
    ("winreg/mrulist*", EventCategory.OPENING),
    ("binary_cookies", EventCategory.WEB),
    ("chrome_*", EventCategory.WEB),
    ("esedb/msie_webcache", EventCategory.WEB),
    ("firefox_*", EventCategory.WEB),
    ("msiecf", EventCategory.WEB),
    ("opera_*", EventCategory.WEB),
    ("plist/safari_*", EventCategory.WEB),
    ("sqlite/chrome_*", EventCategory.WEB),
    ("sqlite/firefox_*", EventCategory.WEB),
    ("sqlite/safari_*", EventCategory.WEB),
    ("winreg/windows_typed_urls*", EventCategory.WEB),
    ("winevt", EventCategory.EVENT_LOG),
    ("winevtx", EventCategory.EVENT_LOG),
    ("winreg", EventCategory.REGISTRY),
)


@lru_cache(maxsize=1024)
def event_category(parser: str | None) -> EventCategory | None:
    """Return the category of the events of a parser, such as "winreg/bam"."""
    if not parser:
        return None
    for rule, category in _RULES:
        if rule.endswith("*"):
            if parser.startswith(rule[:-1]):
                return category
        elif parser == rule or parser.startswith(f"{rule}/"):
            return category
    return None
