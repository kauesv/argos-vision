import json

import pytest

from domain.models import (
    AIAnalysisActionConfig,
    AIAnalysisModelConfig,
    AIAnalysisRuleAction,
    AIAnalysisRuleActionConfig,
    AIAnalysisRuleConfig,
    AIAnalysisRuleWithActions,
)
from services.llms.ai_analysis import AIAnalysisService


def _rule_with_action() -> AIAnalysisRuleWithActions:
    return AIAnalysisRuleWithActions(
        rule=AIAnalysisRuleConfig(
            id=10,
            guild_id=123,
            rule_type="spam",
            violation_description="No spam",
            severity="medium",
        ),
        actions=[
            AIAnalysisRuleAction(
                rule_action=AIAnalysisRuleActionConfig(
                    id=20,
                    guild_id=123,
                    rule_id=10,
                    action_id=30,
                    execution_order=1,
                ),
                action=AIAnalysisActionConfig(
                    id=30,
                    guild_id=123,
                    name="Notify",
                    action_type="notification",
                ),
            )
        ],
    )


def test_build_prompt_contains_rules_messages_and_message_rule_tasks() -> None:
    payload = {
        "batch_id": 99,
        "guild_id": 123,
        "channel_id": 456,
        "collection_minutes": 15,
        "messages": [
            {
                "id": 1,
                "author_id": 2,
                "author": "user",
                "content": "hello",
                "created_at": "2026-07-28T10:00:00+00:00",
            }
        ],
    }

    prompt = AIAnalysisService._build_prompt(payload, [_rule_with_action()])
    data = json.loads(prompt)

    assert data["batch_id"] == 99
    assert data["configured_rule_count"] == 1
    assert data["message_count"] == 1
    assert data["message_rule_task_count"] == 1
    assert data["rules"][0]["rule_id"] == 10
    assert data["rules"][0]["actions"][0]["action_id"] == 30
    assert data["messages"][0]["content"] == "hello"
    assert data["message_rule_tasks"] == [{"message_id": 1, "rule_id": 10}]


def test_build_langsmith_config_omits_none_metadata_and_adds_runtime_tags() -> None:
    service = AIAnalysisService(
        model_config=AIAnalysisModelConfig(
            guild_id=123,
            organization="OpenAI",
            model="gpt-test",
            api_key="secret",
        )
    )

    config = service._build_langsmith_config(
        {
            "guild_id": 123,
            "channel_id": 456,
        }
    )

    assert config["run_name"] == "ai_analysis_llm"
    assert config["metadata"] == {
        "feature": "ai_analysis",
        "guild_id": "123",
        "channel_id": "456",
        "provider": "OpenAI",
        "model": "gpt-test",
    }
    assert "batch_id" not in config["metadata"]
    assert config["tags"] == [
        "feature:ai_analysis",
        "guild:123",
        "channel:456",
        "provider:OpenAI",
        "model:gpt-test",
    ]


@pytest.mark.asyncio
async def test_ainvoke_requires_at_least_one_rule() -> None:
    service = AIAnalysisService(
        model_config=AIAnalysisModelConfig(
            guild_id=123,
            organization="OpenAI",
            model="gpt-test",
            api_key="secret",
        )
    )

    with pytest.raises(ValueError, match="requires at least one configured rule"):
        await service.ainvoke({}, [])
