from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from domain.enums import LogType
from domain.models import AIAnalysisActionConfig, AIAnalysisBatch
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


COLOR_FAILURE = 0xD83A34
COLOR_BATCH = 0x2F80ED
COLOR_BATCH_SUCCESS = 0x27AE60
COLOR_BATCH_WARNING = 0xF2994A
COLOR_ACTION_SUCCESS = 0x1F8B4C
COLOR_ACTION_FAILURE = 0xC0392B
MAX_FIELD_VALUE_LENGTH = 1024
INACCESSIBLE_DISCORD_CHANNEL_CODES = {10003, 50001, 50013}


@dataclass(frozen=True, slots=True)
class LogEmbedField:
    name: str
    value: str
    inline: bool = True


@dataclass(frozen=True, slots=True)
class LogEmbed:
    title: str
    description: str
    color: int
    fields: list[LogEmbedField] = field(default_factory=list)
    footer: str | None = None
    timestamp: datetime | None = None


@dataclass(frozen=True, slots=True)
class ActionLogEntry:
    channel_id: int
    batch_id: int
    action: AIAnalysisActionConfig
    rule_id: int
    message_ids: list[int]
    user_id: int
    error: Exception | None = None

    @property
    def message_id(self) -> int:
        return self.message_ids[0] if self.message_ids else 0


class DiscordLogClient(Protocol):
    async def send_embed(
        self,
        *,
        channel_id: int,
        embed: LogEmbed,
        content: str | None = None,
    ) -> str:
        ...

    async def edit_embed(
        self,
        *,
        channel_id: int,
        message_id: str,
        embed: LogEmbed,
        content: str | None = None,
    ) -> None:
        ...


def _truncate(value: object, *, limit: int = MAX_FIELD_VALUE_LENGTH) -> str:
    text = str(value) if value is not None else "-"
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _field(name: str, value: object, *, inline: bool = True) -> LogEmbedField:
    return LogEmbedField(name=name, value=_truncate(value), inline=inline)


def _is_inaccessible_discord_channel_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    code = getattr(exc, "code", None)
    return code in INACCESSIBLE_DISCORD_CHANNEL_CODES or status_code == 403


class AIAnalysisLogService:
    def __init__(
        self,
        repository: AiAnalysisRepository,
        client: DiscordLogClient,
    ) -> None:
        self.repository = repository
        self.client = client

    @staticmethod
    def field(name: str, value: object, *, inline: bool = True) -> LogEmbedField:
        return _field(name, value, inline=inline)

    async def batch_created(self, batch: AIAnalysisBatch) -> None:
        await self.log_batch_phase(
            batch,
            phase="pending",
            summary="Batch criado aguardando envio para a fila.",
        )

    async def batch_queued(
        self,
        batch: AIAnalysisBatch,
        *,
        job_id: str,
    ) -> None:
        await self.log_batch_phase(
            batch,
            phase="queued",
            summary="Batch enfileirado para processamento.",
            extra_fields=[_field("RQ Job", job_id, inline=False)],
        )

    async def batch_processing(self, batch: AIAnalysisBatch) -> None:
        await self.log_batch_phase(
            batch,
            phase="processing",
            summary="Worker iniciou o processamento do batch.",
        )

    async def batch_sent_to_ai(
        self,
        batch: AIAnalysisBatch,
        *,
        messages_count: int,
        rules_count: int,
        rule_ids: list[int],
    ) -> None:
        await self.log_batch_phase(
            batch,
            phase="ai_analysis",
            summary="Batch enviado para analise da IA.",
            extra_fields=[
                _field("Mensagens", messages_count),
                _field("Regras", rules_count),
                _field("Rule IDs", ", ".join(str(rule_id) for rule_id in rule_ids), inline=False),
            ],
        )

    async def batch_result_received(
        self,
        batch: AIAnalysisBatch,
        *,
        violations_count: int,
        violation_rule_ids: list[int],
    ) -> None:
        await self.log_batch_phase(
            batch,
            phase="result",
            summary="Resultado da IA recebido.",
            extra_fields=[
                _field("Violacoes", violations_count),
                _field(
                    "Regras violadas",
                    ", ".join(str(rule_id) for rule_id in violation_rule_ids) or "-",
                    inline=False,
                ),
            ],
        )

    async def batch_actions_executed(
        self,
        batch: AIAnalysisBatch,
        *,
        violations_count: int,
    ) -> None:
        await self.log_batch_phase(
            batch,
            phase="actions",
            summary="Acoes configuradas foram processadas.",
            extra_fields=[_field("Violacoes avaliadas", violations_count)],
        )

    async def batch_processed(self, batch: AIAnalysisBatch) -> None:
        await self.log_batch_phase(
            batch,
            phase="processed",
            summary="Batch processado com sucesso.",
            color=COLOR_BATCH_SUCCESS,
        )

    async def batch_failed(
        self,
        batch: AIAnalysisBatch | None,
        *,
        batch_id: int,
        guild_id: int | None,
        channel_id: int | None,
        error: Exception | str,
    ) -> None:
        if batch is not None:
            await self.log_batch_phase(
                batch,
                phase="failed",
                summary="Batch falhou durante o processamento.",
                color=COLOR_FAILURE,
                extra_fields=[
                    _field("Erro", type(error).__name__ if isinstance(error, Exception) else "Failure"),
                    _field("Mensagem", error, inline=False),
                ],
            )
        if guild_id is not None:
            await self.failure(
                guild_id=guild_id,
                title="Falha no processamento de batch",
                description=f"Batch `{batch_id}` falhou.",
                fields=[
                    _field("Batch", batch_id),
                    _field("Canal", f"<#{channel_id}>" if channel_id is not None else "-"),
                    _field("Erro", type(error).__name__ if isinstance(error, Exception) else "Failure"),
                    _field("Mensagem", error, inline=False),
                ],
            )

    async def action_succeeded(
        self,
        *,
        guild_id: int,
        channel_id: int,
        batch_id: int,
        action: AIAnalysisActionConfig,
        rule_id: int,
        message_id: int,
        message_ids: list[int] | None = None,
        user_id: int,
    ) -> None:
        await self._emit_append(
            guild_id=guild_id,
            log_type=LogType.ACTION,
            embed=LogEmbed(
                title="Acao executada",
                description=f"`{action.action_type}` executada para <@{user_id}>.",
                color=COLOR_ACTION_SUCCESS,
                fields=self._action_fields(
                    channel_id=channel_id,
                    batch_id=batch_id,
                    action=action,
                    rule_id=rule_id,
                    message_id=message_id,
                    message_ids=message_ids,
                    user_id=user_id,
                ),
                footer="Argos Vision AI Analysis",
                timestamp=datetime.now(UTC),
            ),
        )

    async def action_failed(
        self,
        *,
        guild_id: int,
        channel_id: int,
        batch_id: int,
        action: AIAnalysisActionConfig,
        rule_id: int,
        message_id: int,
        message_ids: list[int] | None = None,
        user_id: int,
        error: Exception,
        emit_action_log: bool = True,
    ) -> None:
        embed = LogEmbed(
            title="Falha ao executar acao",
            description=f"`{action.action_type}` falhou para <@{user_id}>.",
            color=COLOR_ACTION_FAILURE,
            fields=[
                *self._action_fields(
                    channel_id=channel_id,
                    batch_id=batch_id,
                    action=action,
                    rule_id=rule_id,
                    message_id=message_id,
                    message_ids=message_ids,
                    user_id=user_id,
                ),
                _field("Erro", type(error).__name__),
                _field("Mensagem", error, inline=False),
            ],
            footer="Argos Vision AI Analysis",
            timestamp=datetime.now(UTC),
        )
        if emit_action_log:
            await self._emit_append(guild_id=guild_id, log_type=LogType.ACTION, embed=embed)
        await self._emit_append(guild_id=guild_id, log_type=LogType.FAILURE, embed=embed)

    async def actions_processed_for_user(
        self,
        *,
        guild_id: int,
        user_id: int,
        entries: list[ActionLogEntry],
    ) -> None:
        if not entries:
            return

        failures_count = sum(1 for entry in entries if entry.error is not None)
        success_count = len(entries) - failures_count
        first_entry = entries[0]
        title = "Acoes processadas"
        description = f"{len(entries)} action(s) processada(s) para <@{user_id}>."
        color = (
            COLOR_ACTION_FAILURE
            if failures_count == len(entries)
            else COLOR_BATCH_WARNING
            if failures_count
            else COLOR_ACTION_SUCCESS
        )
        fields = [
            _field("Batch", first_entry.batch_id),
            _field("Canal", f"<#{first_entry.channel_id}>"),
            _field("Usuario", f"<@{user_id}>"),
            _field("Sucessos", success_count),
            _field("Falhas", failures_count),
            _field("Acoes processadas", self._action_summary(entries), inline=False),
        ]
        await self._emit_append(
            guild_id=guild_id,
            log_type=LogType.ACTION,
            embed=LogEmbed(
                title=title,
                description=description,
                color=color,
                fields=fields,
                footer="Argos Vision AI Analysis",
                timestamp=datetime.now(UTC),
            ),
        )

    async def failure(
        self,
        *,
        guild_id: int,
        title: str,
        description: str,
        fields: list[LogEmbedField] | None = None,
    ) -> None:
        await self._emit_append(
            guild_id=guild_id,
            log_type=LogType.FAILURE,
            embed=LogEmbed(
                title=title,
                description=description,
                color=COLOR_FAILURE,
                fields=fields or [],
                footer="Argos Vision AI Analysis",
                timestamp=datetime.now(UTC),
            ),
        )

    async def log_batch_phase(
        self,
        batch: AIAnalysisBatch,
        *,
        phase: str,
        summary: str,
        color: int | None = None,
        extra_fields: list[LogEmbedField] | None = None,
    ) -> None:
        if batch.id is None:
            return

        configs = await self._target_configs(batch.guild_id, LogType.MESSAGE_BATCHES)
        if not configs:
            return

        embed = self._batch_embed(
            batch,
            phase=phase,
            summary=summary,
            color=color or self._batch_color(phase),
            extra_fields=extra_fields or [],
        )
        config = configs[0]
        await self._send_or_edit_batch_embed(
            batch=batch,
            channel_id=config.channel_id,
            embed=embed,
        )

    async def _emit_append(
        self,
        *,
        guild_id: int,
        log_type: LogType,
        embed: LogEmbed,
    ) -> None:
        configs = await self._target_configs(guild_id, log_type)
        if not configs:
            return

        for config in configs:
            try:
                await self.client.send_embed(channel_id=config.channel_id, embed=embed)
            except Exception as exc:
                if _is_inaccessible_discord_channel_error(exc):
                    await self._disable_inaccessible_log_config(
                        guild_id=guild_id,
                        channel_id=config.channel_id,
                        log_type=log_type,
                        error=exc,
                    )
                    continue
                logging.exception(
                    "[ai_analysis_log] falha ao enviar log type=%s guild=%s channel=%s",
                    log_type.value,
                    guild_id,
                    config.channel_id,
                )

    async def _send_or_edit_batch_embed(
        self,
        *,
        batch: AIAnalysisBatch,
        channel_id: int,
        embed: LogEmbed,
    ) -> None:
        if batch.id is None:
            return

        if batch.log_message_id:
            try:
                await self.client.edit_embed(
                    channel_id=channel_id,
                    message_id=batch.log_message_id,
                    embed=embed,
                )
                return
            except Exception as exc:
                if _is_inaccessible_discord_channel_error(exc):
                    await self._disable_inaccessible_log_config(
                        guild_id=batch.guild_id,
                        channel_id=channel_id,
                        log_type=LogType.MESSAGE_BATCHES,
                        error=exc,
                    )
                    return
                logging.exception(
                    "[ai_analysis_log] falha ao editar log de batch, tentando recriar "
                    "channel=%s message=%s",
                    channel_id,
                    batch.log_message_id,
                )

        try:
            message_id = await self.client.send_embed(channel_id=channel_id, embed=embed)
            batch.log_message_id = message_id
            await self.repository.batches.set_batch_log_message_id(batch.id, message_id)
        except Exception as exc:
            if _is_inaccessible_discord_channel_error(exc):
                await self._disable_inaccessible_log_config(
                    guild_id=batch.guild_id,
                    channel_id=channel_id,
                    log_type=LogType.MESSAGE_BATCHES,
                    error=exc,
                )
                return
            logging.exception(
                "[ai_analysis_log] falha ao enviar log de batch channel=%s",
                channel_id,
            )

    async def _target_configs(self, guild_id: int, log_type: LogType):
        try:
            configs = await self.repository.audits.list_log_channel_configs(guild_id)
        except Exception:
            logging.exception(
                "[ai_analysis_log] falha ao consultar canais de log guild=%s type=%s",
                guild_id,
                log_type.value,
            )
            return []
        return [config for config in configs if config.log_type == log_type.value]

    async def _disable_inaccessible_log_config(
        self,
        *,
        guild_id: int,
        channel_id: int,
        log_type: LogType,
        error: Exception,
    ) -> None:
        status_code = getattr(error, "status_code", None) or getattr(error, "status", None)
        code = getattr(error, "code", None)
        message = getattr(error, "message", None) or str(error)
        logging.warning(
            "[ai_analysis_log] canal de log inacessivel; desativando config "
            "type=%s guild=%s channel=%s status=%s code=%s message=%s",
            log_type.value,
            guild_id,
            channel_id,
            status_code,
            code,
            message,
        )
        try:
            await self.repository.audits.soft_delete_log_channel_config(
                guild_id,
                channel_id,
                log_type.value,
            )
        except Exception:
            logging.exception(
                "[ai_analysis_log] falha ao desativar canal de log inacessivel "
                "type=%s guild=%s channel=%s",
                log_type.value,
                guild_id,
                channel_id,
            )

    def _batch_embed(
        self,
        batch: AIAnalysisBatch,
        *,
        phase: str,
        summary: str,
        color: int,
        extra_fields: list[LogEmbedField],
    ) -> LogEmbed:
        fields = [
            _field("Batch", batch.id),
            _field("Fase", phase),
            _field("Status", batch.status),
            _field("Canal", f"<#{batch.channel_id}>"),
            _field("Fila", batch.queue_name or "-"),
            _field("Trigger", batch.trigger_type),
            _field("Mensagens", batch.message_count),
            _field("Tentativas", batch.attempt_count),
        ]
        if batch.rq_job_id:
            fields.append(_field("RQ Job", batch.rq_job_id, inline=False))
        if batch.source_batch_id:
            fields.append(_field("Batch origem", batch.source_batch_id))
        fields.extend(extra_fields)

        return LogEmbed(
            title=f"Batch de analise #{batch.id}",
            description=summary,
            color=color,
            fields=fields,
            footer="Argos Vision AI Analysis",
            timestamp=datetime.now(UTC),
        )

    @staticmethod
    def _batch_color(phase: str) -> int:
        if phase == "processed":
            return COLOR_BATCH_SUCCESS
        if phase == "failed":
            return COLOR_FAILURE
        if phase in {"queued", "actions"}:
            return COLOR_BATCH_WARNING
        return COLOR_BATCH

    @staticmethod
    def _action_fields(
        *,
        channel_id: int,
        batch_id: int,
        action: AIAnalysisActionConfig,
        rule_id: int,
        message_id: int,
        message_ids: list[int] | None,
        user_id: int,
    ) -> list[LogEmbedField]:
        message_ids = message_ids or [message_id]
        message_field_name = (
            "Mensagens"
            if action.action_type == "delete_violation_messages" and len(message_ids) > 1
            else "Mensagem"
        )
        message_field_value = (
            ", ".join(str(item) for item in message_ids)
            if message_field_name == "Mensagens"
            else str(message_id)
        )
        fields = [
            _field("Batch", batch_id),
            _field("Canal", f"<#{channel_id}>"),
            _field("Usuario", f"<@{user_id}>"),
            _field("Regra", rule_id),
            _field(message_field_name, message_field_value),
            _field("Action", action.id),
            _field("Tipo", action.action_type),
            _field("Nome", action.name),
        ]
        if action.role_id is not None:
            fields.append(_field("Cargo", f"<@&{action.role_id}>"))
        if action.duration_seconds is not None:
            fields.append(_field("Duracao", f"{action.duration_seconds}s"))
        if action.delete_message_seconds is not None:
            fields.append(_field("Apagar msgs", f"{action.delete_message_seconds}s"))
        return fields

    @staticmethod
    def _action_summary(entries: list[ActionLogEntry]) -> str:
        lines: list[str] = []
        for index, entry in enumerate(entries, start=1):
            action = entry.action
            status = "FALHA" if entry.error is not None else "OK"
            lines.append(f"{index}. {status} - `{action.action_type}` (Action `{action.id}`)")
            if action.action_type == "delete_violation_messages" and len(entry.message_ids) > 1:
                message_label = "Mensagens"
                message_value = ", ".join(str(message_id) for message_id in entry.message_ids)
            else:
                message_label = "Mensagem"
                message_value = str(entry.message_id)
            lines.append(f"   Regra `{entry.rule_id}` | {message_label} `{message_value}`")
            details = []
            if action.name:
                details.append(f"Nome: {action.name}")
            if action.role_id is not None:
                details.append(f"Cargo: <@&{action.role_id}>")
            if action.duration_seconds is not None:
                details.append(f"Duracao: {action.duration_seconds}s")
            if action.delete_message_seconds is not None:
                details.append(f"Apagar msgs: {action.delete_message_seconds}s")
            if details:
                lines.append(f"   {' | '.join(details)}")
            if entry.error is not None:
                lines.append(f"   Erro: {type(entry.error).__name__}: {entry.error}")
        return "\n".join(lines)
