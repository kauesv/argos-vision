from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from bot_discord.features.ai_analysis.presentation.discord.tasks.ai_analysis_collection import (
    _build_batch_payload,
    _collect_messages,
    _is_transient_discord_http_error,
    _serialize_attachment,
    _serialize_message,
    _serialize_reaction,
)
from domain.models import AIAnalysisChannelConfig


class FakeAuthor:
    def __init__(self, author_id: int, *, bot: bool = False, label: str = "user") -> None:
        self.id = author_id
        self.bot = bot
        self.label = label

    def __str__(self) -> str:
        return self.label


class FakeHistory:
    def __init__(self, messages: list[object]) -> None:
        self.messages = messages

    def __aiter__(self):
        self._index = 0
        return self

    async def __anext__(self):
        if self._index >= len(self.messages):
            raise StopAsyncIteration
        message = self.messages[self._index]
        self._index += 1
        return message


class FakeChannel:
    def __init__(self, messages: list[object]) -> None:
        self.guild = SimpleNamespace(id=123)
        self.id = 456
        self.messages = messages
        self.history_kwargs = None

    def history(self, **kwargs):
        self.history_kwargs = kwargs
        return FakeHistory(self.messages)


def _message(
    message_id: int,
    *,
    author_id: int = 10,
    bot: bool = False,
    webhook_id: int | None = None,
    created_at: datetime | None = None,
):
    return SimpleNamespace(
        id=message_id,
        author=FakeAuthor(author_id, bot=bot),
        webhook_id=webhook_id,
        content=f"message {message_id}",
        tts=False,
        embeds=[],
        attachments=[],
        reactions=[],
        created_at=created_at or datetime(2026, 7, 28, 12, message_id, tzinfo=UTC),
        edited_at=None,
        jump_url=f"https://discord.test/{message_id}",
    )


def test_serialize_attachment_copies_discord_attachment_fields() -> None:
    attachment = SimpleNamespace(
        id=1,
        filename="file.txt",
        url="https://cdn.test/file.txt",
        size=42,
        content_type="text/plain",
        proxy_url="https://proxy.test/file.txt",
    )

    assert _serialize_attachment(attachment) == {
        "id": 1,
        "filename": "file.txt",
        "url": "https://cdn.test/file.txt",
        "size": 42,
        "content_type": "text/plain",
        "proxy_url": "https://proxy.test/file.txt",
    }


def test_serialize_reaction_copies_reaction_summary_fields() -> None:
    reaction = SimpleNamespace(emoji="👍", count=3, me=False)

    assert _serialize_reaction(reaction) == {
        "emoji": "👍",
        "count": 3,
        "me": False,
    }


def test_serialize_message_includes_content_metadata_and_nested_payloads() -> None:
    created_at = datetime(2026, 7, 28, 12, 0, tzinfo=UTC)
    edited_at = datetime(2026, 7, 28, 12, 5, tzinfo=UTC)
    message = _message(1, created_at=created_at)
    message.author = FakeAuthor(10, label="user#0001")
    message.attachments = [
        SimpleNamespace(
            id=2,
            filename="image.png",
            url="https://cdn.test/image.png",
            size=100,
            content_type="image/png",
            proxy_url="https://proxy.test/image.png",
        )
    ]
    message.reactions = [SimpleNamespace(emoji="x", count=1, me=True)]
    message.edited_at = edited_at

    payload = _serialize_message(message)

    assert payload["id"] == 1
    assert payload["author_id"] == 10
    assert payload["author"] == "user#0001"
    assert payload["attachments"][0]["filename"] == "image.png"
    assert payload["reactions"][0]["emoji"] == "x"
    assert payload["created_at"] == created_at.isoformat()
    assert payload["edited_at"] == edited_at.isoformat()


def test_build_batch_payload_serializes_collection_context_and_messages() -> None:
    last_message_at = datetime(2026, 7, 28, 11, 0, tzinfo=UTC)
    config = AIAnalysisChannelConfig(
        guild_id=123,
        channel_id=456,
        collection_minutes=15,
        last_message_at=last_message_at,
    )

    payload = _build_batch_payload(config, [_message(1), _message(2)])

    assert payload["guild_id"] == 123
    assert payload["channel_id"] == 456
    assert payload["collection_minutes"] == 15
    assert payload["last_message_at"] == last_message_at.isoformat()
    assert payload["collected_count"] == 2
    assert [message["id"] for message in payload["messages"]] == [1, 2]


@pytest.mark.asyncio
async def test_collect_messages_filters_bots_and_webhooks_and_returns_newest_timestamp() -> None:
    included = _message(1)
    bot_message = _message(2, bot=True)
    webhook_message = _message(3, webhook_id=999)
    newest = _message(4)
    after = datetime(2026, 7, 28, 10, 0, tzinfo=UTC)
    channel = FakeChannel([included, bot_message, webhook_message, newest])

    messages, newest_message_at = await _collect_messages(channel, after)

    assert messages == [included, newest]
    assert newest_message_at == newest.created_at
    assert channel.history_kwargs == {
        "oldest_first": True,
        "limit": None,
        "after": after,
    }


@pytest.mark.asyncio
async def test_collect_messages_returns_none_timestamp_when_no_user_messages_exist() -> None:
    channel = FakeChannel([_message(1, bot=True), _message(2, webhook_id=999)])

    messages, newest_message_at = await _collect_messages(channel, None)

    assert messages == []
    assert newest_message_at is None
    assert channel.history_kwargs == {
        "oldest_first": True,
        "limit": None,
    }


def test_is_transient_discord_http_error_accepts_server_error_statuses() -> None:
    assert _is_transient_discord_http_error(SimpleNamespace(status=503)) is True
    assert _is_transient_discord_http_error(SimpleNamespace(status=400)) is False
