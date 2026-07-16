from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from calendar import monthrange
from decimal import Decimal

from langsmith import Client
from langsmith import utils as langsmith_utils

from config import Settings
from utils.casting import to_decimal, to_int


@dataclass(frozen=True, slots=True)
class UsageReport:
    scope_label: str
    start_time: datetime
    end_time: datetime
    run_count: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    prompt_cost: Decimal
    completion_cost: Decimal
    total_cost: Decimal
    model_breakdown: list[tuple[str, int, Decimal]]


class LangSmithUsageError(RuntimeError):
    """Base error for LangSmith usage reporting failures.

    This isolates observability/reporting failures from the rest of the bot.
    The main reason is that LangSmith is an external dependency for reporting,
    but not the source of truth for whether the Discord bot itself should keep
    operating.
    """


class LangSmithUsageLimitError(LangSmithUsageError):
    """Raised when LangSmith rejects usage access due to quota or rate limits.

    This exists so Discord commands can return a clear warning about exceeded
    LangSmith limits instead of surfacing a generic integration failure.
    """


class LangSmithUsageService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _build_client(self) -> Client:
        if not self.settings.langsmith_api_key:
            raise LangSmithUsageError("LANGSMITH_API_KEY nao configurada.")
        if not self.settings.langsmith_project:
            raise LangSmithUsageError("LANGSMITH_PROJECT nao configurado.")

        return Client(api_key=self.settings.langsmith_api_key)

    @staticmethod
    def _is_limit_error(exc: Exception) -> bool:
        if isinstance(exc, langsmith_utils.LangSmithRateLimitError):
            return True

        message = str(exc).lower()
        limit_markers = (
            "rate limit",
            "429",
            "trace limit",
            "usage limit",
            "monthly limit",
            "credit card",
            "5000 traces",
            "quota",
            "exceeded",
        )
        return any(marker in message for marker in limit_markers)

    def _wrap_query_error(self, exc: Exception) -> LangSmithUsageError:
        if self._is_limit_error(exc):
            return LangSmithUsageLimitError(
                "O LangSmith atingiu um limite de uso ou ingestao. "
                "Novos traces podem nao estar sendo registrados, entao este relatorio "
                "pode estar incompleto ou desatualizado, tente novamente mais tarde."
            )
        return LangSmithUsageError(f"Falha ao consultar o LangSmith: {exc}")

    @staticmethod
    def _build_filter(
        *,
        guild_id: int,
        channel_id: int | None = None,
        provider: str | None = None,
        model: str | None = None,
    ) -> str:
        parts = [
            'has(tags, "feature:ai_analysis")',
            f'has(tags, "guild:{guild_id}")',
        ]
        if channel_id is not None:
            parts.append(f'has(tags, "channel:{channel_id}")')
        if provider:
            parts.append(f'has(tags, "provider:{provider}")')
        if model:
            parts.append(f'has(tags, "model:{model}")')
        return f"and({', '.join(parts)})"

    @staticmethod
    def _resolve_period(
        *,
        period_type: str,
        value: int,
        year: int | None = None,
    ) -> tuple[datetime, datetime]:
        now = datetime.now(UTC)

        if period_type == "hours":
            return now - timedelta(hours=value), now

        if period_type == "days":
            return now - timedelta(days=value), now

        if period_type != "month":
            raise LangSmithUsageError(f"Tipo de periodo invalido: {period_type}")

        if value < 1 or value > 12:
            raise LangSmithUsageError("Para `month`, o valor deve estar entre 1 e 12.")

        resolved_year = year or now.year
        start_time = datetime(resolved_year, value, 1, tzinfo=UTC)
        last_day = monthrange(resolved_year, value)[1]
        end_time = datetime(
            resolved_year,
            value,
            last_day,
            23,
            59,
            59,
            999999,
            tzinfo=UTC,
        )
        return start_time, min(end_time, now)

    def build_report(
        self,
        *,
        guild_id: int,
        period_type: str,
        value: int,
        year: int | None = None,
        channel_id: int | None = None,
        provider: str | None = None,
        model: str | None = None,
        scope_label: str,
    ) -> UsageReport:
        client = self._build_client()
        start_time, end_time = self._resolve_period(
            period_type=period_type,
            value=value,
            year=year,
        )
        filter_query = self._build_filter(
            guild_id=guild_id,
            channel_id=channel_id,
            provider=provider,
            model=model,
        )
        try:
            stats = client.get_run_stats(
                project_names=[self.settings.langsmith_project],
                run_type="llm",
                start_time=start_time.isoformat(),
                end_time=end_time.isoformat(),
                filter=filter_query,
            )

            runs = client.list_runs(
                project_name=self.settings.langsmith_project,
                run_type="llm",
                start_time=start_time,
                filter=filter_query,
            )
        except Exception as exc:
            raise self._wrap_query_error(exc) from exc

        per_model: dict[str, dict[str, Decimal | int]] = {}
        for run in runs:
            if run.start_time is None or run.start_time > end_time:
                continue
            model_name = "desconhecido"
            extra = run.extra or {}
            metadata = extra.get("metadata") if isinstance(extra, dict) else None
            if isinstance(metadata, dict):
                model_name = str(metadata.get("model") or model_name)

            bucket = per_model.setdefault(
                model_name,
                {"runs": 0, "cost": Decimal("0")},
            )
            bucket["runs"] = int(bucket["runs"]) + 1
            bucket["cost"] = to_decimal(bucket["cost"]) + to_decimal(run.total_cost)

        model_breakdown = sorted(
            (
                (model_name, int(values["runs"]), to_decimal(values["cost"]))
                for model_name, values in per_model.items()
            ),
            key=lambda item: (item[2], item[1], item[0]),
            reverse=True,
        )

        return UsageReport(
            scope_label=scope_label,
            start_time=start_time,
            end_time=end_time,
            run_count=to_int(stats.get("run_count")),
            prompt_tokens=to_int(stats.get("prompt_tokens")),
            completion_tokens=to_int(stats.get("completion_tokens")),
            total_tokens=to_int(stats.get("total_tokens")),
            prompt_cost=to_decimal(stats.get("prompt_cost")),
            completion_cost=to_decimal(stats.get("completion_cost")),
            total_cost=to_decimal(stats.get("total_cost")),
            model_breakdown=model_breakdown[:5],
        )
