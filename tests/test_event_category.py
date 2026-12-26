from __future__ import annotations

import pytest

from omoikane.core.event_category import EventCategory, event_category


@pytest.mark.parametrize(
    ("parser", "category"),
    [
        ("prefetch", EventCategory.EXECUTION),
        ("winreg/amcache", EventCategory.EXECUTION),
        ("winreg/bagmru/shell_items", EventCategory.OPENING),
        ("winreg/mrulistex_string", EventCategory.OPENING),
        ("olecf/olecf_automatic_destinations/lnk", EventCategory.OPENING),
        ("winreg/windows_typed_urls_time", EventCategory.WEB),
        ("chrome_cache", EventCategory.WEB),
        ("sqlite/firefox_history", EventCategory.WEB),
        ("winevt", EventCategory.EVENT_LOG),
        ("winevtx", EventCategory.EVENT_LOG),
        ("winreg/windows_run", EventCategory.REGISTRY),
        # Only whole names match, unless a rule ends with "*".
        ("lnkx", None),
        ("esedb/file_history", None),
        ("mft", None),
        ("", None),
        (None, None),
    ],
)
def test_event_category(parser: str | None, category: EventCategory | None) -> None:
    assert event_category(parser) is category
