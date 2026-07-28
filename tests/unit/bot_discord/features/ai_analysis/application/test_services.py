from datetime import UTC, datetime

import pytest

from bot_discord.features.ai_analysis.application.services import (
    AIAnalysisConfigurationService,
    AIAnalysisSetupService,
    MAX_CHANNEL_COLLECTION_MINUTES,
    MIN_CHANNEL_COLLECTION_MINUTES,
)
from domain.models import (
    AIAnalysisChannelConfig,
    AIAnalysisChannelRuleConfig,
    AIAnalysisModelConfig,
    AIAnalysisRuleConfig,
    Guild,
)


class FakeGuildRepository:
    def __init__(self, guild: Guild | None) -> None:
        self.guild = guild

    async def get_guild(self, guild_id: int) -> Guild | None:
        if self.guild is None or self.guild.id != guild_id:
            return None
        return self.guild

    async def set_ai_analysis_enabled(
        self,
        guild_id: int,
        *,
        is_enabled: bool,
    ) -> Guild | None:
        if self.guild is None or self.guild.id != guild_id:
            return None
        self.guild.ai_analysis_enabled = is_enabled
        return self.guild


class FakeChannelRepository:
    def __init__(
        self,
        channels: list[AIAnalysisChannelConfig] | None = None,
        links: list[AIAnalysisChannelRuleConfig] | None = None,
    ) -> None:
        self.channels = channels or []
        self.links = links or []
        self.deleted_channels: list[tuple[int, int]] = []

    async def list_channel_configs(
        self,
        guild_id: int | None = None,
    ) -> list[AIAnalysisChannelConfig]:
        if guild_id is None:
            return list(self.channels)
        return [channel for channel in self.channels if channel.guild_id == guild_id]

    async def get_channel_config(
        self,
        guild_id: int,
        channel_id: int,
    ) -> AIAnalysisChannelConfig | None:
        return next(
            (
                channel
                for channel in self.channels
                if channel.guild_id == guild_id and channel.channel_id == channel_id
            ),
            None,
        )

    async def upsert_channel_config(
        self,
        config: AIAnalysisChannelConfig,
    ) -> AIAnalysisChannelConfig:
        persisted = AIAnalysisChannelConfig(
            id=config.id or 1,
            guild_id=config.guild_id,
            channel_id=config.channel_id,
            collection_minutes=config.collection_minutes,
            last_message_at=config.last_message_at,
        )
        self.channels = [
            channel
            for channel in self.channels
            if not (
                channel.guild_id == config.guild_id
                and channel.channel_id == config.channel_id
            )
        ]
        self.channels.append(persisted)
        return persisted

    async def list_channel_rule_configs(
        self,
        guild_id: int,
        channel_id: int | None = None,
        rule_id: int | None = None,
    ) -> list[AIAnalysisChannelRuleConfig]:
        links = [link for link in self.links if link.guild_id == guild_id]
        if channel_id is not None:
            links = [link for link in links if link.channel_id == channel_id]
        if rule_id is not None:
            links = [link for link in links if link.rule_id == rule_id]
        return links

    async def list_rule_ids_for_channel(self, guild_id: int, channel_id: int) -> list[int]:
        return [
            link.rule_id
            for link in self.links
            if link.guild_id == guild_id and link.channel_id == channel_id
        ]

    async def replace_channel_rules(
        self,
        *,
        guild_id: int,
        channel_id: int,
        rule_ids: list[int],
    ) -> list[AIAnalysisChannelRuleConfig]:
        self.links = [
            link
            for link in self.links
            if not (link.guild_id == guild_id and link.channel_id == channel_id)
        ]
        created = [
            AIAnalysisChannelRuleConfig(
                id=index,
                guild_id=guild_id,
                channel_id=channel_id,
                rule_id=rule_id,
            )
            for index, rule_id in enumerate(rule_ids, start=1)
        ]
        self.links.extend(created)
        return created

    async def delete_channel_config(self, guild_id: int, channel_id: int) -> None:
        self.deleted_channels.append((guild_id, channel_id))
        self.channels = [
            channel
            for channel in self.channels
            if not (channel.guild_id == guild_id and channel.channel_id == channel_id)
        ]


class FakeRuleRepository:
    def __init__(self, rules: list[AIAnalysisRuleConfig] | None = None) -> None:
        self.rules = rules or []

    async def list_rules(self, guild_id: int) -> list[AIAnalysisRuleConfig]:
        return [rule for rule in self.rules if rule.guild_id == guild_id]


class FakeProviderRepository:
    def __init__(self, models: list[AIAnalysisModelConfig] | None = None) -> None:
        self.models = models or []

    async def list_model_configs(self, guild_id: int) -> list[AIAnalysisModelConfig]:
        return [model for model in self.models if model.guild_id == guild_id]

    async def get_enabled_model_config(self, guild_id: int) -> AIAnalysisModelConfig | None:
        return next(
            (
                model
                for model in self.models
                if model.guild_id == guild_id and model.is_enabled
            ),
            None,
        )


class FakeRepository:
    def __init__(
        self,
        *,
        guild: Guild | None = None,
        channels: list[AIAnalysisChannelConfig] | None = None,
        links: list[AIAnalysisChannelRuleConfig] | None = None,
        rules: list[AIAnalysisRuleConfig] | None = None,
        models: list[AIAnalysisModelConfig] | None = None,
    ) -> None:
        self.guilds = FakeGuildRepository(guild)
        self.channels = FakeChannelRepository(channels, links)
        self.rules = FakeRuleRepository(rules)
        self.providers = FakeProviderRepository(models)


def _active_guild(*, ai_analysis_enabled: bool = True) -> Guild:
    return Guild(
        id=123,
        name="Guild",
        is_enabled=True,
        ai_analysis_enabled=ai_analysis_enabled,
    )


def _rule(rule_id: int = 10) -> AIAnalysisRuleConfig:
    return AIAnalysisRuleConfig(
        id=rule_id,
        guild_id=123,
        rule_type="spam",
        violation_description="No spam",
        severity="medium",
    )


def _model(model_id: int = 20) -> AIAnalysisModelConfig:
    return AIAnalysisModelConfig(
        id=model_id,
        guild_id=123,
        organization="OpenAI",
        model="gpt-test",
        api_key="secret",
        is_enabled=True,
    )


@pytest.mark.asyncio
async def test_set_service_enabled_rejects_activation_until_required_setup_is_complete() -> None:
    repository = FakeRepository(guild=_active_guild(ai_analysis_enabled=False))
    service = AIAnalysisSetupService(repository)

    with pytest.raises(ValueError, match="Conclua o checklist obrigatorio"):
        await service.set_service_enabled(123, is_enabled=True)


@pytest.mark.asyncio
async def test_set_service_enabled_updates_guild_when_setup_is_complete() -> None:
    repository = FakeRepository(
        guild=_active_guild(ai_analysis_enabled=False),
        channels=[
            AIAnalysisChannelConfig(
                guild_id=123,
                channel_id=456,
                collection_minutes=15,
            )
        ],
        links=[
            AIAnalysisChannelRuleConfig(
                guild_id=123,
                channel_id=456,
                rule_id=10,
            )
        ],
        rules=[_rule()],
        models=[_model()],
    )
    service = AIAnalysisSetupService(repository)

    status = await service.set_service_enabled(123, is_enabled=True)

    assert status.is_ready is True
    assert repository.guilds.guild.ai_analysis_enabled is True


@pytest.mark.asyncio
async def test_upsert_channel_config_validates_collection_interval() -> None:
    service = AIAnalysisConfigurationService(FakeRepository(guild=_active_guild()))

    with pytest.raises(ValueError, match="intervalo de coleta"):
        await service.upsert_channel_config(
            guild_id=123,
            channel_id=456,
            collection_minutes=MIN_CHANNEL_COLLECTION_MINUTES - 1,
        )

    with pytest.raises(ValueError, match="intervalo de coleta"):
        await service.upsert_channel_config(
            guild_id=123,
            channel_id=456,
            collection_minutes=MAX_CHANNEL_COLLECTION_MINUTES + 1,
        )


@pytest.mark.asyncio
async def test_upsert_channel_config_deduplicates_and_persists_rule_links() -> None:
    repository = FakeRepository(
        guild=_active_guild(),
        rules=[_rule(10), _rule(11)],
    )
    service = AIAnalysisConfigurationService(repository)
    last_message_at = datetime(2026, 7, 28, 12, 0, tzinfo=UTC)

    config = await service.upsert_channel_config(
        guild_id=123,
        channel_id=456,
        collection_minutes=15,
        rule_ids=[10, 10, 11],
        last_message_at=last_message_at,
    )

    assert config.id == 1
    assert config.last_message_at == last_message_at
    assert await repository.channels.list_rule_ids_for_channel(123, 456) == [10, 11]


@pytest.mark.asyncio
async def test_can_remove_channel_blocks_last_watched_channel_when_service_is_active() -> None:
    repository = FakeRepository(
        guild=_active_guild(),
        channels=[
            AIAnalysisChannelConfig(
                guild_id=123,
                channel_id=456,
                collection_minutes=15,
            )
        ],
        links=[
            AIAnalysisChannelRuleConfig(
                guild_id=123,
                channel_id=456,
                rule_id=10,
            )
        ],
        rules=[_rule()],
        models=[_model()],
    )
    service = AIAnalysisSetupService(repository)

    guard = await service.can_remove_channel(123, 456)

    assert guard.allowed is False
    assert guard.message is not None
    assert "ultimo canal monitorado" in guard.message
