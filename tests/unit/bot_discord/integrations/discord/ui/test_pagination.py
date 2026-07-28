from bot_discord.integrations.discord.ui.pagination import paginate_lines


def test_paginate_lines_returns_empty_page_when_no_lines_are_available() -> None:
    pages = paginate_lines(
        title="Rules",
        lines=[],
        empty_message="No rules.",
    )

    assert len(pages) == 1
    assert pages[0].title == "Rules"
    assert pages[0].description == "No rules."


def test_paginate_lines_splits_pages_without_exceeding_description_limit() -> None:
    pages = paginate_lines(
        title="Rules",
        lines=["abc", "def", "ghi"],
        empty_message="No rules.",
        max_description_chars=7,
    )

    assert [page.description for page in pages] == ["abc\ndef", "ghi"]


def test_paginate_lines_keeps_single_long_line_as_one_page() -> None:
    pages = paginate_lines(
        title="Rules",
        lines=["abcdefgh"],
        empty_message="No rules.",
        max_description_chars=4,
    )

    assert len(pages) == 1
    assert pages[0].description == "abcdefgh"
