from datetime import UTC, datetime
from typing import Any

from bot_discord.features.ai_analysis.application.dto import (
    AIAnalysisSettingsSnapshot,
    AIAnalysisSetupStatus,
    SetupMutationGuard,
)
from domain.models import (
    AIAnalysisActionConfig,
    AIAnalysisChannelConfig,
    AIAnalysisChannelRuleConfig,
    AIAnalysisLogChannelConfig,
    AIAnalysisProviderConfig,
    AIAnalysisModelConfig,
    AIAnalysisRuleAction,
    AIAnalysisRuleActionConfig,
    AIAnalysisRuleConfig,
    AIAnalysisRuleWithActions,
    Guild,
)
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


MIN_CHANNEL_COLLECTION_MINUTES = 2
MAX_CHANNEL_COLLECTION_MINUTES = 120


class AIAnalysisSetupService:
    def __init__(self, repository: AiAnalysisRepository) -> None:
        self.repository = repository

    async def get_status(self, guild_id: int) -> AIAnalysisSetupStatus:
        guild = await self.repository.guilds.get_guild(guild_id)
        channel_configs = await self.repository.channels.list_channel_configs(guild_id)
        channel_rule_links = await self.repository.channels.list_channel_rule_configs(guild_id)
        model_configs = await self.repository.providers.list_model_configs(guild_id)
        enabled_model = await self.repository.providers.get_enabled_model_config(guild_id)
        rules = await self.repository.rules.list_rules(guild_id)

        return AIAnalysisSetupStatus(
            guild_id=guild_id,
            guild_enabled=guild.is_enabled if guild is not None else False,
            ai_analysis_enabled=guild.ai_analysis_enabled if guild is not None else False,
            watched_channels_count=len(channel_configs),
            channel_rule_links_count=len(channel_rule_links),
            models_count=len(model_configs),
            enabled_models_count=1 if enabled_model is not None else 0,
            rules_count=len(rules),
        )

    async def is_ready(self, guild_id: int) -> bool:
        status = await self.get_status(guild_id)
        return status.is_ready

    async def set_service_enabled(
        self,
        guild_id: int,
        *,
        is_enabled: bool,
    ) -> AIAnalysisSetupStatus:
        if is_enabled:
            status = await self.get_status(guild_id)
            if not status.guild_enabled:
                raise ValueError(
                    "A guild esta inativa no sistema. O servico de analise por IA permanece desativado."
                )
            if status.missing_required_setup_steps:
                pending = "; ".join(status.missing_required_setup_steps)
                raise ValueError(
                    "Conclua o checklist obrigatorio antes de ativar o servico de analise por IA. "
                    f"Pendencias: {pending}."
                )

        updated = await self.repository.guilds.set_ai_analysis_enabled(
            guild_id,
            is_enabled=is_enabled,
        )
        if updated is None:
            raise LookupError(f"Guild {guild_id} nao encontrada para atualizar ai_analysis_enabled.")
        return await self.get_status(guild_id)

    async def can_remove_channel(self, guild_id: int, channel_id: int) -> SetupMutationGuard:
        status = await self.get_status(guild_id)
        if not status.is_service_active:
            return SetupMutationGuard(allowed=True)

        channel_configs = await self.repository.channels.list_channel_configs(guild_id)
        if len(channel_configs) <= 1 and any(config.channel_id == channel_id for config in channel_configs):
            return SetupMutationGuard(
                allowed=False,
                message=(
                    "Nao e permitido remover o ultimo canal monitorado. "
                    "Adicione outro canal antes para nao interromper a analise ou desative o serviço no /ai_analysis settings"
                ),
            )
        return SetupMutationGuard(allowed=True)

    async def can_disable_model(self, guild_id: int, model_id: int) -> SetupMutationGuard:
        status = await self.get_status(guild_id)
        if not status.is_service_active:
            return SetupMutationGuard(allowed=True)

        enabled_model = await self.repository.providers.get_enabled_model_config(guild_id)
        if enabled_model is not None and enabled_model.id == model_id:
            model_configs = await self.repository.providers.list_model_configs(guild_id)
            enabled_models = [config for config in model_configs if config.is_enabled]
            if len(enabled_models) <= 1:
                return SetupMutationGuard(
                    allowed=False,
                    message=(
                        "Nao e permitido desativar o ultimo modelo ativo."
                        "Ative outro modelo antes para nao interromper a analise ou desative o servico no /ai_analysis settings"
                    ),
                )
        return SetupMutationGuard(allowed=True)

    async def can_remove_rule(self, guild_id: int, rule_id: int) -> SetupMutationGuard:
        return SetupMutationGuard(allowed=True)


def _truncate_list(values: list[str], *, limit: int = 5) -> list[str]:
    if len(values) <= limit:
        return values
    remaining = len(values) - limit
    return [*values[:limit], f"... e mais {remaining} item(ns)"]


def _format_action_config(action: AIAnalysisActionConfig) -> str:
    if action.action_type == "ban":
        return f"apagar={action.delete_message_seconds}s"
    if action.action_type == "mute":
        return f"duracao={action.duration_seconds}s"
    if action.action_type in {"add_role", "remove_role"}:
        return f"cargo={action.role_id}"
    if action.action_type == "delete_violation_messages":
        return "mensagens violadas"
    if action.action_type == "notification":
        return "template configurado"
    return "sem parametros"


class AIAnalysisConfigurationService:
    def __init__(self, repository: AiAnalysisRepository) -> None:
        self.repository = repository
        self.setup_service = AIAnalysisSetupService(repository)

    async def ensure_discord_guild(self, guild: Any) -> Guild:
        from bot_discord.integrations.discord.sync.guild_sync import ensure_guild_exists

        return await ensure_guild_exists(self.repository, guild)

    async def get_setup_progress_message(self, guild_id: int) -> str:
        status = await self.setup_service.get_status(guild_id)
        if not status.guild_enabled:
            return "Guild inativa no sistema. O servico de analise por IA nao sera executado."
        if not status.ai_analysis_enabled:
            return (
                f"Servico de analise por IA desativado neste servidor. "
                f"Setup configurado: {status.completed_required_steps}/{status.total_required_steps}."
            )
        if status.is_ready:
            return (
                f"Setup obrigatorio concluido ({status.progress_label}). "
                "A guild esta pronta para processar analises."
            )

        pending = "; ".join(status.missing_steps)
        return f"Setup obrigatorio: {status.progress_label}. Pendencias: {pending}."

    async def get_setup_status(self, guild_id: int) -> AIAnalysisSetupStatus:
        return await self.setup_service.get_status(guild_id)

    async def set_service_enabled(
        self,
        guild_id: int,
        *,
        is_enabled: bool,
    ) -> AIAnalysisSetupStatus:
        return await self.setup_service.set_service_enabled(guild_id, is_enabled=is_enabled)

    async def list_channel_configs(self, guild_id: int) -> list[AIAnalysisChannelConfig]:
        return await self.repository.channels.list_channel_configs(guild_id)

    async def get_channel_config(
        self,
        guild_id: int,
        channel_id: int,
    ) -> AIAnalysisChannelConfig | None:
        return await self.repository.channels.get_channel_config(guild_id, channel_id)

    async def upsert_channel_config(
        self,
        *,
        guild_id: int,
        channel_id: int,
        collection_minutes: int,
        rule_ids: list[int] | None = None,
        config_id: int | None = None,
        last_message_at: datetime | None = None,
    ) -> AIAnalysisChannelConfig:
        if not MIN_CHANNEL_COLLECTION_MINUTES <= collection_minutes <= MAX_CHANNEL_COLLECTION_MINUTES:
            raise ValueError(
                "O intervalo de coleta deve estar entre "
                f"{MIN_CHANNEL_COLLECTION_MINUTES} e {MAX_CHANNEL_COLLECTION_MINUTES} minutos. "
                "A verificacao global roda a cada 1 minuto."
            )

        validated_rule_ids = (
            await self._validate_channel_rule_ids(guild_id, rule_ids)
            if rule_ids is not None
            else None
        )
        config = await self.repository.channels.upsert_channel_config(
            AIAnalysisChannelConfig(
                id=config_id,
                guild_id=guild_id,
                channel_id=channel_id,
                collection_minutes=collection_minutes,
                last_message_at=last_message_at or datetime.now(UTC),
            )
        )
        if validated_rule_ids is not None:
            await self.repository.channels.replace_channel_rules(
                guild_id=guild_id,
                channel_id=channel_id,
                rule_ids=validated_rule_ids,
            )
        return config

    async def set_channel_interval(
        self,
        *,
        guild_id: int,
        channel_id: int,
        collection_minutes: int,
    ) -> AIAnalysisChannelConfig:
        existing = await self.get_channel_config(guild_id, channel_id)
        last_message_at = datetime.now(UTC)
        if existing and existing.last_message_at is not None:
            last_message_at = existing.last_message_at

        return await self.upsert_channel_config(
            guild_id=guild_id,
            channel_id=channel_id,
            collection_minutes=collection_minutes,
            config_id=existing.id if existing else None,
            last_message_at=last_message_at,
        )

    async def remove_channel_config(
        self,
        guild_id: int,
        channel_id: int,
    ) -> None:
        await self.repository.channels.delete_channel_config(guild_id, channel_id)

    async def list_channel_rule_configs(
        self,
        guild_id: int,
        channel_id: int | None = None,
        rule_id: int | None = None,
    ) -> list[AIAnalysisChannelRuleConfig]:
        return await self.repository.channels.list_channel_rule_configs(
            guild_id,
            channel_id,
            rule_id,
        )

    async def list_rule_ids_for_channel(self, guild_id: int, channel_id: int) -> list[int]:
        return await self.repository.channels.list_rule_ids_for_channel(guild_id, channel_id)

    async def _validate_channel_rule_ids(self, guild_id: int, rule_ids: list[int]) -> list[int]:
        if not rule_ids:
            raise ValueError("Selecione ao menos uma regra para monitorar o canal.")

        unique_rule_ids = list(dict.fromkeys(rule_ids))
        rules_by_id = {
            rule.id: rule
            for rule in await self.list_rules(guild_id)
            if rule.id is not None
        }
        missing_rule_ids = [rule_id for rule_id in unique_rule_ids if rule_id not in rules_by_id]
        if missing_rule_ids:
            formatted = ", ".join(str(rule_id) for rule_id in missing_rule_ids)
            raise LookupError(f"Regra(s) nao encontrada(s) nesta guild: {formatted}.")
        return unique_rule_ids

    async def replace_channel_rules(
        self,
        *,
        guild_id: int,
        channel_id: int,
        rule_ids: list[int],
    ) -> list[AIAnalysisChannelRuleConfig]:
        channel = await self.get_channel_config(guild_id, channel_id)
        if channel is None:
            raise LookupError("O canal informado nao esta monitorado nesta guild.")

        unique_rule_ids = await self._validate_channel_rule_ids(guild_id, rule_ids)

        return await self.repository.channels.replace_channel_rules(
            guild_id=guild_id,
            channel_id=channel_id,
            rule_ids=unique_rule_ids,
        )

    async def add_rule_to_channel(
        self,
        *,
        guild_id: int,
        channel_id: int,
        rule_id: int,
    ) -> AIAnalysisChannelRuleConfig:
        existing_rule_ids = await self.list_rule_ids_for_channel(guild_id, channel_id)
        created = await self.replace_channel_rules(
            guild_id=guild_id,
            channel_id=channel_id,
            rule_ids=[*existing_rule_ids, rule_id],
        )
        return created[-1]

    async def remove_rule_from_channel(
        self,
        *,
        guild_id: int,
        channel_id: int,
        rule_id: int,
    ) -> None:
        await self.repository.channels.delete_channel_rule_config(
            guild_id,
            channel_id,
            rule_id,
        )
        if not await self.repository.channels.list_rule_ids_for_channel(guild_id, channel_id):
            await self.remove_channel_config(guild_id, channel_id)

    async def remove_channel_config_checked(
        self,
        guild_id: int,
        channel_id: int,
    ) -> SetupMutationGuard:
        guard = await self.setup_service.can_remove_channel(guild_id, channel_id)
        if not guard.allowed:
            return guard
        await self.remove_channel_config(guild_id, channel_id)
        return SetupMutationGuard(allowed=True)

    async def list_log_channel_configs(self, guild_id: int) -> list[AIAnalysisLogChannelConfig]:
        return await self.repository.audits.list_log_channel_configs(guild_id)

    async def get_log_channel_config(
        self,
        guild_id: int,
        channel_id: int,
        log_type: str,
    ) -> AIAnalysisLogChannelConfig | None:
        return await self.repository.audits.get_log_channel_config(guild_id, channel_id, log_type)

    async def upsert_log_channel_config(
        self,
        *,
        guild_id: int,
        channel_id: int,
        log_type: str,
    ) -> AIAnalysisLogChannelConfig:
        return await self.repository.audits.upsert_log_channel_config(
            AIAnalysisLogChannelConfig(
                guild_id=guild_id,
                channel_id=channel_id,
                log_type=log_type,
            )
        )

    async def remove_log_channel_config(
        self,
        guild_id: int,
        channel_id: int,
        log_type: str,
    ) -> None:
        await self.repository.audits.soft_delete_log_channel_config(guild_id, channel_id, log_type)

    async def list_model_configs(self, guild_id: int) -> list[AIAnalysisModelConfig]:
        return await self.repository.providers.list_model_configs(guild_id)

    async def list_provider_configs(self, guild_id: int) -> list[AIAnalysisProviderConfig]:
        return await self.repository.providers.list_provider_configs(guild_id)

    async def get_provider_config_by_id(
        self,
        guild_id: int,
        provider_id: int,
    ) -> AIAnalysisProviderConfig | None:
        return await self.repository.providers.get_provider_config_by_id(guild_id, provider_id)

    async def upsert_provider_config(
        self,
        *,
        guild_id: int,
        organization: str,
        api_key: str,
    ) -> AIAnalysisProviderConfig:
        organization = organization.strip()
        api_key = api_key.strip()
        if not organization:
            raise ValueError("O provider nao pode ser vazio.")
        if not api_key:
            raise ValueError("A API key do provider nao pode ser vazia.")

        return await self.repository.providers.upsert_provider_config(
            AIAnalysisProviderConfig(
                guild_id=guild_id,
                organization=organization,
                api_key=api_key,
            )
        )

    async def get_model_config(
        self,
        guild_id: int,
        organization: str,
        model: str,
    ) -> AIAnalysisModelConfig | None:
        return await self.repository.providers.get_model_config(guild_id, organization, model)

    async def get_model_config_by_id(
        self,
        guild_id: int,
        model_id: int,
    ) -> AIAnalysisModelConfig | None:
        return await self.repository.providers.get_model_config_by_id(guild_id, model_id)

    async def upsert_model_config_with_provider_key(
        self,
        *,
        guild_id: int,
        organization: str,
        model: str,
        api_key: str | None,
        is_enabled: bool = True,
        config_id: int | None = None,
    ) -> AIAnalysisModelConfig:
        organization = organization.strip()
        model = model.strip()
        api_key = api_key.strip() if api_key else ""

        if not organization:
            raise ValueError("O provider nao pode ser vazio.")
        if not model:
            raise ValueError("O modelo nao pode ser vazio.")

        existing = await self.repository.providers.get_model_config(
            guild_id,
            organization,
            model,
        )
        if existing is not None and existing.id != config_id:
            raise ValueError("Ja existe esse modelo configurado para este provider.")

        if not api_key:
            if config_id is not None:
                current_config = await self.repository.providers.get_model_config_by_id(
                    guild_id,
                    config_id,
                )
                if current_config is not None:
                    api_key = current_config.api_key

            if not api_key:
                provider_api_key = await self.repository.providers.get_provider_config_api_key(
                    guild_id,
                    organization,
                )
                if provider_api_key is not None:
                    api_key = provider_api_key

        if not api_key:
            raise ValueError("API key obrigatoria para o primeiro modelo deste provider.")

        return await self.repository.providers.upsert_model_config(
            AIAnalysisModelConfig(
                id=config_id,
                guild_id=guild_id,
                organization=organization,
                model=model,
                api_key=api_key,
                is_enabled=is_enabled,
            )
        )

    async def upsert_model_config(
        self,
        *,
        guild_id: int,
        organization: str,
        model: str,
        is_enabled: bool = True,
        model_id: int | None = None,
    ) -> AIAnalysisModelConfig:
        return await self.upsert_model_config_with_provider_key(
            guild_id=guild_id,
            organization=organization,
            model=model,
            api_key=None,
            is_enabled=is_enabled,
            config_id=model_id,
        )

    async def set_model_enabled_checked(
        self,
        guild_id: int,
        model_id: int,
        *,
        is_enabled: bool,
    ) -> tuple[SetupMutationGuard, AIAnalysisModelConfig | None]:
        if not is_enabled:
            guard = await self.setup_service.can_disable_model(guild_id, model_id)
            if not guard.allowed:
                return guard, None

        updated = await self.repository.providers.set_model_enabled_by_id(
            guild_id,
            model_id,
            is_enabled=is_enabled,
        )
        return SetupMutationGuard(allowed=True), updated

    async def list_rules(self, guild_id: int) -> list[AIAnalysisRuleConfig]:
        return await self.repository.rules.list_rules(guild_id)

    async def list_rules_with_actions(self, guild_id: int) -> list[AIAnalysisRuleWithActions]:
        return await self.repository.actions.list_rules_with_actions(guild_id)

    async def list_rules_with_actions_for_channel(
        self,
        guild_id: int,
        channel_id: int,
    ) -> list[AIAnalysisRuleWithActions]:
        rule_ids = await self.repository.channels.list_rule_ids_for_channel(guild_id, channel_id)
        return await self.repository.actions.list_rules_with_actions_by_ids(guild_id, rule_ids)

    async def get_rule(self, rule_id: int) -> AIAnalysisRuleConfig | None:
        return await self.repository.rules.get_rule(rule_id)

    async def upsert_rule(
        self,
        *,
        guild_id: int,
        rule_type: str,
        violation_description: str,
        severity: str,
        rule_id: int | None = None,
    ) -> AIAnalysisRuleConfig:
        return await self.repository.rules.upsert_rule(
            AIAnalysisRuleConfig(
                id=rule_id,
                guild_id=guild_id,
                rule_type=rule_type,
                violation_description=violation_description,
                severity=severity,
            )
        )

    async def remove_rule(self, rule_id: int) -> None:
        await self.repository.rules.soft_delete_rule(rule_id)

    async def remove_rule_checked(
        self,
        guild_id: int,
        rule_id: int,
    ) -> SetupMutationGuard:
        guard = await self.setup_service.can_remove_rule(guild_id, rule_id)
        if not guard.allowed:
            return guard
        affected_channel_ids = await self.repository.channels.list_channel_ids_for_rule(
            guild_id,
            rule_id,
        )
        await self.remove_rule(rule_id)
        await self.repository.channels.delete_channel_rules_for_rule(guild_id, rule_id)
        for channel_id in affected_channel_ids:
            remaining_rule_ids = await self.repository.channels.list_rule_ids_for_channel(
                guild_id,
                channel_id,
            )
            if not remaining_rule_ids:
                await self.remove_channel_config(guild_id, channel_id)
        return SetupMutationGuard(allowed=True)

    async def list_actions(self, guild_id: int) -> list[AIAnalysisActionConfig]:
        return await self.repository.actions.list_actions(guild_id)

    async def get_action(self, action_id: int) -> AIAnalysisActionConfig | None:
        return await self.repository.actions.get_action(action_id)

    async def upsert_action(
        self,
        *,
        guild_id: int,
        name: str,
        action_type: str,
        delete_message_seconds: int | None = None,
        duration_seconds: int | None = None,
        role_id: int | None = None,
        message_template: str | None = None,
        notification_delivery: str = "channel",
        is_enabled: bool = True,
        action_id: int | None = None,
    ) -> AIAnalysisActionConfig:
        action = self._build_action_config(
            action_id=action_id,
            guild_id=guild_id,
            name=name,
            action_type=action_type,
            delete_message_seconds=delete_message_seconds,
            duration_seconds=duration_seconds,
            role_id=role_id,
            message_template=message_template,
            notification_delivery=notification_delivery,
            is_enabled=is_enabled,
        )
        existing_actions = await self.list_actions(guild_id)
        if any(
            existing.name.lower() == action.name.lower()
            and existing.id != action_id
            for existing in existing_actions
        ):
            raise ValueError("Ja existe uma acao ativa com esse nome nesta guild.")
        return await self.repository.actions.upsert_action(action)

    @staticmethod
    def _build_action_config(
        *,
        action_id: int | None,
        guild_id: int,
        name: str,
        action_type: str,
        delete_message_seconds: int | None,
        duration_seconds: int | None,
        role_id: int | None,
        message_template: str | None,
        notification_delivery: str,
        is_enabled: bool,
    ) -> AIAnalysisActionConfig:
        name = name.strip()
        if not name:
            raise ValueError("O nome da acao nao pode ser vazio.")

        if action_type == "ban":
            delete_message_seconds = 86400 if delete_message_seconds is None else delete_message_seconds
            if not 0 <= delete_message_seconds <= 604800:
                raise ValueError("delete_message_seconds deve estar entre 0 e 604800.")
            duration_seconds = None
            role_id = None
            message_template = None
            notification_delivery = "channel"
        elif action_type == "kick":
            delete_message_seconds = None
            duration_seconds = None
            role_id = None
            message_template = None
            notification_delivery = "channel"
        elif action_type == "mute":
            duration_seconds = 3600 if duration_seconds is None else duration_seconds
            if not 1 <= duration_seconds <= 2419200:
                raise ValueError("duration_seconds deve estar entre 1 e 2419200.")
            delete_message_seconds = None
            role_id = None
            message_template = None
            notification_delivery = "channel"
        elif action_type in {"add_role", "remove_role"}:
            if role_id is None:
                raise ValueError(f"role_id e obrigatorio para a acao {action_type}.")
            delete_message_seconds = None
            duration_seconds = None
            message_template = None
            notification_delivery = "channel"
        elif action_type == "delete_violation_messages":
            delete_message_seconds = None
            duration_seconds = None
            role_id = None
            message_template = None
            notification_delivery = "channel"
        elif action_type == "notification":
            message_template = (
                message_template
                or "{user_mention}, sua mensagem violou a regra: {rule_description}"
            ).strip()
            if not message_template:
                raise ValueError("message_template nao pode ser vazio para notification.")
            if notification_delivery not in ("dm", "channel"):
                raise ValueError("notification_delivery deve ser `dm` ou `channel`.")
            delete_message_seconds = None
            duration_seconds = None
            role_id = None
        else:
            raise ValueError(f"Tipo de acao invalido: {action_type}.")

        return AIAnalysisActionConfig(
            id=action_id,
            guild_id=guild_id,
            name=name,
            action_type=action_type,
            delete_message_seconds=delete_message_seconds,
            duration_seconds=duration_seconds,
            role_id=role_id,
            message_template=message_template,
            notification_delivery=notification_delivery,
            is_enabled=is_enabled,
        )

    async def remove_action(self, action_id: int) -> None:
        action = await self.get_action(action_id)
        if action is None:
            await self.repository.actions.delete_action(action_id)
            return

        linked_rule_ids = await self.repository.actions.list_active_rule_ids_for_action(
            action.guild_id,
            action_id,
        )
        if linked_rule_ids:
            rules_by_id = {
                rule.id: rule
                for rule in await self.list_rules(action.guild_id)
                if rule.id is not None
            }
            formatted_rules = ", ".join(
                (
                    f"`{rule_id}` {rules_by_id[rule_id].rule_type}/{rules_by_id[rule_id].severity}"
                    if rule_id in rules_by_id
                    else f"`{rule_id}`"
                )
                for rule_id in linked_rule_ids
            )
            raise ValueError(
                "Nao e possivel remover esta acao porque ela esta vinculada as regras: "
                f"{formatted_rules}. Remova ou atualize esses vinculos antes."
            )

        await self.repository.actions.delete_action(action_id)

    async def link_action_to_rule(
        self,
        *,
        guild_id: int,
        rule_id: int,
        action_id: int,
        execution_order: int,
        is_enabled: bool = True,
    ) -> AIAnalysisRuleActionConfig:
        rule = await self.get_rule(rule_id)
        if rule is None or rule.guild_id != guild_id:
            raise LookupError(f"Regra {rule_id} nao encontrada nesta guild.")

        action = await self.get_action(action_id)
        if action is None or action.guild_id != guild_id:
            raise LookupError(f"Acao {action_id} nao encontrada nesta guild.")

        existing_links = await self.list_rule_actions(
            guild_id,
            rule_id,
            include_disabled=True,
        )
        if any(item.rule_action.action_id == action_id for item in existing_links):
            raise ValueError("Esta acao ja esta vinculada a regra informada.")
        if any(item.rule_action.execution_order == execution_order for item in existing_links):
            raise ValueError("Ja existe uma acao vinculada a esta regra com essa ordem.")

        return await self.repository.actions.upsert_rule_action(
            AIAnalysisRuleActionConfig(
                guild_id=guild_id,
                rule_id=rule_id,
                action_id=action_id,
                execution_order=execution_order,
                is_enabled=is_enabled,
            )
        )

    async def list_rule_actions(
        self,
        guild_id: int,
        rule_id: int | None = None,
        *,
        include_disabled: bool = False,
    ) -> list[AIAnalysisRuleAction]:
        return await self.repository.actions.list_rule_actions(
            guild_id,
            rule_id,
            include_disabled=include_disabled,
        )

    async def replace_rule_actions(
        self,
        *,
        guild_id: int,
        rule_id: int,
        action_ids: list[int],
    ) -> list[AIAnalysisRuleActionConfig]:
        if not action_ids:
            raise ValueError("Selecione ao menos uma acao para a regra.")

        unique_action_ids = list(dict.fromkeys(action_ids))
        existing_links = await self.list_rule_actions(
            guild_id,
            rule_id,
            include_disabled=True,
        )
        if len(existing_links) <= 1 and any(
            item.rule_action.action_id not in unique_action_ids
            for item in existing_links
        ):
            raise ValueError(
                "Nao e possivel remover a unica acao vinculada a regra. "
                "Adicione outra acao a regra antes de remover a atual."
            )
        for item in existing_links:
            await self.repository.actions.delete_rule_action(item.rule_action.id or 0)

        created: list[AIAnalysisRuleActionConfig] = []
        for index, action_id in enumerate(unique_action_ids, start=1):
            created.append(
                await self.link_action_to_rule(
                    guild_id=guild_id,
                    rule_id=rule_id,
                    action_id=action_id,
                    execution_order=index,
                )
            )
        return created

    async def unlink_rule_action(self, guild_id: int, rule_action_id: int) -> None:
        rule_action = await self.repository.actions.get_rule_action(rule_action_id)
        if rule_action is None or rule_action.guild_id != guild_id:
            raise LookupError(f"Vinculo regra-acao {rule_action_id} nao encontrado nesta guild.")
        active_links = await self.list_rule_actions(guild_id, rule_action.rule_id)
        if len(active_links) <= 1 and any(
            item.rule_action.id == rule_action_id
            for item in active_links
        ):
            raise ValueError(
                "Nao e possivel remover este vinculo porque a regra ficaria sem acoes. "
                "Atualize a regra selecionando outra acao antes de remover este vinculo ou remove a regra e crie uma nova"
            )
        await self.repository.actions.delete_rule_action(rule_action_id)

    async def get_settings_snapshot(self, guild_id: int) -> AIAnalysisSettingsSnapshot:
        guild = await self.repository.guilds.get_guild(guild_id)
        channel_configs = await self.list_channel_configs(guild_id)
        channel_rule_links = await self.list_channel_rule_configs(guild_id)
        log_configs = await self.list_log_channel_configs(guild_id)
        model_configs = await self.list_model_configs(guild_id)
        rules = await self.list_rules(guild_id)
        actions = await self.list_actions(guild_id)
        setup_status = await self.get_setup_status(guild_id)

        rules_by_id = {rule.id: rule for rule in rules if rule.id is not None}
        rule_labels_by_channel: dict[int, list[str]] = {}
        for link in channel_rule_links:
            rule = rules_by_id.get(link.rule_id)
            label = f"{rule.rule_type}/{rule.severity}" if rule is not None else str(link.rule_id)
            rule_labels_by_channel.setdefault(link.channel_id, []).append(label)
        watched_channels = _truncate_list(
            [
                (
                    f"<#{config.channel_id}> ({config.collection_minutes}m) | "
                    f"regras: {', '.join(rule_labels_by_channel.get(config.channel_id, [])) or 'nenhuma'}"
                )
                for config in channel_configs
            ]
        )
        log_channels = _truncate_list(
            [f"<#{config.channel_id}> ({config.log_type})" for config in log_configs]
        )
        models = _truncate_list(
            [
                f"`{config.id}` {config.organization}/{config.model}"
                f"{' [ativa]' if config.is_enabled else ''}"
                for config in model_configs
            ]
        )
        rules_preview = _truncate_list(
            [
                f"`{rule.id}` {rule.rule_type}/{rule.severity}"
                for rule in rules
            ]
        )
        actions_preview = _truncate_list(
            [
                f"`{action.id}` {action.name}/{action.action_type} ({_format_action_config(action)})"
                for action in actions
            ]
        )

        if setup_status.guild_enabled and setup_status.missing_required_setup_steps:
            next_steps = setup_status.missing_required_setup_steps
        else:
            next_steps = setup_status.missing_steps or ["Nenhuma pendencia obrigatoria."]
        checklist_lines = [
            f"[{'x' if setup_status.has_rules else ' '}] Regra cadastrada",
            f"[{'x' if setup_status.has_watched_channel else ' '}] Canal monitorado",
            f"[{'x' if setup_status.has_enabled_model else ' '}] Modelo ativo",
        ]

        return AIAnalysisSettingsSnapshot(
            guild_name=guild.name if guild else str(guild_id),
            guild_status_label="Ativa" if setup_status.guild_enabled else "Inativa",
            service_status_label="Ativo" if setup_status.ai_analysis_enabled else "Desativado",
            checklist_lines=checklist_lines,
            watched_channels=watched_channels,
            log_channels=log_channels,
            models=models,
            rules=[*rules_preview, *([f"Acoes: {', '.join(actions_preview)}"] if actions_preview else [])],
            setup_summary=(
                f"Obrigatorio concluido: {setup_status.progress_label} | "
                f"canais={setup_status.watched_channels_count} | "
                f"vinculos canal-regra={setup_status.channel_rule_links_count} | "
                f"modelos={setup_status.models_count} "
                f"(ativos={setup_status.enabled_models_count}) | "
                f"regras={setup_status.rules_count}"
            ),
            status_label="Pronto" if setup_status.is_ready else "Pendente",
            progress_label=setup_status.progress_label,
            next_steps=next_steps,
        )
