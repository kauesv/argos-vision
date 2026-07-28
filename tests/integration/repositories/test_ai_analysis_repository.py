from datetime import UTC, datetime

import pytest

from domain.models import (
    AIAnalysisActionConfig,
    AIAnalysisBatch,
    AIAnalysisChannelConfig,
    AIAnalysisModelConfig,
    AIAnalysisRuleActionConfig,
    AIAnalysisRuleConfig,
    Guild,
)


pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_ai_analysis_repository_persists_core_configuration_graph(ai_repository) -> None:
    guild = await ai_repository.guilds.upsert_guild(
        Guild(
            id=900001,
            name="Integration Guild",
            owner_id=42,
            is_enabled=True,
            ai_analysis_enabled=True,
        )
    )
    model = await ai_repository.providers.upsert_model_config(
        AIAnalysisModelConfig(
            guild_id=guild.id,
            organization="OpenAI",
            model="gpt-test",
            api_key="secret-value",
            is_enabled=True,
        )
    )
    channel = await ai_repository.channels.upsert_channel_config(
        AIAnalysisChannelConfig(
            guild_id=guild.id,
            channel_id=700001,
            collection_minutes=15,
            last_message_at=datetime(2026, 7, 28, 12, 0, tzinfo=UTC),
        )
    )
    rule = await ai_repository.rules.upsert_rule(
        AIAnalysisRuleConfig(
            guild_id=guild.id,
            rule_type="spam",
            violation_description="No spam.",
            severity="medium",
        )
    )
    links = await ai_repository.channels.replace_channel_rules(
        guild_id=guild.id,
        channel_id=channel.channel_id,
        rule_ids=[rule.id, rule.id],
    )
    action = await ai_repository.actions.upsert_action(
        AIAnalysisActionConfig(
            guild_id=guild.id,
            name="Notify",
            action_type="notification",
            message_template="Rule {rule_id}",
            notification_delivery="channel",
        )
    )
    rule_action = await ai_repository.actions.upsert_rule_action(
        AIAnalysisRuleActionConfig(
            guild_id=guild.id,
            rule_id=rule.id,
            action_id=action.id,
            execution_order=1,
        )
    )

    enabled_model = await ai_repository.providers.get_enabled_model_config(guild.id)
    rule_ids = await ai_repository.channels.list_rule_ids_for_channel(
        guild.id,
        channel.channel_id,
    )
    rules_with_actions = await ai_repository.actions.list_rules_with_actions_by_ids(
        guild.id,
        rule_ids,
    )

    assert model.api_key == "secret-value"
    assert enabled_model.id == model.id
    assert len(links) == 1
    assert rule_ids == [rule.id]
    assert rules_with_actions[0].rule.id == rule.id
    assert rules_with_actions[0].actions[0].rule_action.id == rule_action.id
    assert rules_with_actions[0].actions[0].action.message_template == "Rule {rule_id}"


@pytest.mark.asyncio
async def test_batch_repository_status_lifecycle_and_inflight_lookup(ai_repository) -> None:
    guild = await ai_repository.guilds.upsert_guild(
        Guild(id=900002, name="Batch Guild", owner_id=42)
    )
    batch = await ai_repository.batches.create_batch(
        AIAnalysisBatch(
            guild_id=guild.id,
            channel_id=700002,
            queue_name="ai-analysis-collection",
            message_count=2,
            status="pending",
            trigger_type="scheduled",
        )
    )

    assert await ai_repository.batches.has_inflight_batch_for_channel(guild.id, 700002)

    await ai_repository.batches.set_batch_job_id(batch.id, "job-123")
    await ai_repository.batches.mark_batch_processing(batch.id)
    processing = await ai_repository.batches.get_batch(batch.id)

    assert processing.status == "processing"
    assert processing.rq_job_id == "job-123"
    assert processing.attempt_count == 1
    assert processing.processing_started_at is not None

    await ai_repository.batches.mark_batch_processed(batch.id)
    processed = await ai_repository.batches.get_batch(batch.id)

    assert processed.status == "processed"
    assert processed.processed_at is not None
    assert processed.finished_at is not None
    assert not await ai_repository.batches.has_inflight_batch_for_channel(guild.id, 700002)


@pytest.mark.asyncio
async def test_rule_and_channel_rule_explicit_delete_lifecycle(ai_repository) -> None:
    guild = await ai_repository.guilds.upsert_guild(
        Guild(id=900003, name="Rule Guild", owner_id=42)
    )
    await ai_repository.channels.upsert_channel_config(
        AIAnalysisChannelConfig(
            guild_id=guild.id,
            channel_id=700003,
            collection_minutes=15,
        )
    )
    rule = await ai_repository.rules.upsert_rule(
        AIAnalysisRuleConfig(
            guild_id=guild.id,
            rule_type="spam",
            violation_description="No spam.",
            severity="low",
        )
    )
    await ai_repository.channels.replace_channel_rules(
        guild_id=guild.id,
        channel_id=700003,
        rule_ids=[rule.id],
    )

    await ai_repository.rules.soft_delete_rule(rule.id)

    assert await ai_repository.rules.get_rule(rule.id) is None

    await ai_repository.channels.delete_channel_rules_for_rule(guild.id, rule.id)

    assert await ai_repository.channels.list_rule_ids_for_channel(guild.id, 700003) == []
