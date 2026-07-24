import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from domain.models import AIAnalysisModelConfig, AIAnalysisRuleWithActions
from services.llms.ai_analysis_prompts import SYSTEM_PROMPT
from services.llms.ai_analysis_schemas import AIAnalysisResult
from services.llms.ai_model_factory import build_ai_analysis_model


@dataclass(slots=True)
class AIAnalysisService:
    model_config: AIAnalysisModelConfig

    def build_model(self):
        model = build_ai_analysis_model(self.model_config)
        return model.with_structured_output(AIAnalysisResult)

    def _build_langsmith_config(
        self,
        queue_payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        guild_id = queue_payload.get("guild_id")
        channel_id = queue_payload.get("channel_id")
        batch_id = queue_payload.get("batch_id")

        metadata = {
            "feature": "ai_analysis",
            "guild_id": str(guild_id) if guild_id is not None else None,
            "channel_id": str(channel_id) if channel_id is not None else None,
            "batch_id": str(batch_id) if batch_id is not None else None,
            "provider": self.model_config.organization,
            "model": self.model_config.model,
        }
        metadata = {key: value for key, value in metadata.items() if value is not None}

        tags = ["feature:ai_analysis"]
        if guild_id is not None:
            tags.append(f"guild:{guild_id}")
        if channel_id is not None:
            tags.append(f"channel:{channel_id}")
        if batch_id is not None:
            tags.append(f"batch:{batch_id}")
        tags.append(f"provider:{self.model_config.organization}")
        tags.append(f"model:{self.model_config.model}")

        return {
            "run_name": "ai_analysis_llm",
            "metadata": metadata,
            "tags": tags,
        }

    @staticmethod
    def _build_rule_payload(
        rules: Sequence[AIAnalysisRuleWithActions],
    ) -> list[dict[str, Any]]:
        return [
            {
                "rule_id": rule.rule.id,
                "rule_type": rule.rule.rule_type,
                "violation_description": rule.rule.violation_description,
                "severity": rule.rule.severity,
                "actions": [
                    {
                        "rule_action_id": item.rule_action.id,
                        "action_id": item.action.id,
                        "name": item.action.name,
                        "action_type": item.action.action_type,
                        "execution_order": item.rule_action.execution_order,
                    }
                    for item in rule.actions
                ],
            }
            for rule in rules
        ]

    @staticmethod
    def _build_message_payload(
        queue_payload: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        return [
            {
                "id": message.get("id"),
                "author_id": message.get("author_id"),
                "author": message.get("author"),
                "content": message.get("content"),
                "attachments": message.get("attachments", []),
                "reactions": message.get("reactions", []),
                "created_at": message.get("created_at"),
                "edited_at": message.get("edited_at"),
                "jump_url": message.get("jump_url"),
            }
            for message in queue_payload.get("messages", [])
        ]

    @staticmethod
    def _build_message_rule_tasks(
        messages: Sequence[Mapping[str, Any]],
        rules: Sequence[AIAnalysisRuleWithActions],
    ) -> list[dict[str, int | None]]:
        return [
            {
                "message_id": message.get("id"),
                "rule_id": rule.rule.id,
            }
            for message in messages
            for rule in rules
        ]

    @staticmethod
    def _build_prompt(
        queue_payload: Mapping[str, Any],
        rules: Sequence[AIAnalysisRuleWithActions],
    ) -> str:
        rule_payload = AIAnalysisService._build_rule_payload(rules)
        message_payload = AIAnalysisService._build_message_payload(queue_payload)
        message_rule_tasks = AIAnalysisService._build_message_rule_tasks(
            message_payload,
            rules,
        )
        return json.dumps(
            {
                "batch_id": queue_payload.get("batch_id"),
                "guild_id": queue_payload.get("guild_id"),
                "channel_id": queue_payload.get("channel_id"),
                "collection_minutes": queue_payload.get("collection_minutes"),
                "configured_rule_count": len(rule_payload),
                "message_count": len(message_payload),
                "message_rule_task_count": len(message_rule_tasks),
                "rules": rule_payload,
                "messages": message_payload,
                "message_rule_tasks": message_rule_tasks,
            },
            ensure_ascii=False,
            indent=2,
        )

    def invoke(
        self,
        queue_payload: Mapping[str, Any],
        rules: Sequence[AIAnalysisRuleWithActions],
    ) -> AIAnalysisResult:
        if not rules:
            raise ValueError("The AI analysis agent requires at least one configured rule.")

        prompt = self._build_prompt(queue_payload, rules)
        langsmith_config = self._build_langsmith_config(queue_payload)
        result = self.build_model().invoke(
            [
                ("system", SYSTEM_PROMPT),
                (
                    "user",
                    "Analyze the batch below and return only the structured result.\n\n"
                    f"{prompt}",
                ),
            ],
            config=langsmith_config,
        )
        return result

    async def ainvoke(
        self,
        queue_payload: Mapping[str, Any],
        rules: Sequence[AIAnalysisRuleWithActions],
    ) -> AIAnalysisResult:
        if not rules:
            raise ValueError("The AI analysis agent requires at least one configured rule.")

        prompt = self._build_prompt(queue_payload, rules)
        langsmith_config = self._build_langsmith_config(queue_payload)
        result = await self.build_model().ainvoke(
            [
                ("system", SYSTEM_PROMPT),
                (
                    "user",
                    "Analyze the batch below and return only the structured result.\n\n"
                    f"{prompt}",
                ),
            ],
            config=langsmith_config,
        )
        return result
