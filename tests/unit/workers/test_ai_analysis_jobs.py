from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

import workers.ai_analysis_jobs as jobs
from domain.models import AIAnalysisBatch, AIAnalysisModelConfig, AIAnalysisRuleConfig
from services.llms.ai_analysis_schemas import AIAnalysisResult, AIAnalysisSummary


class FakeAsyncContext:
    def __init__(self, value) -> None:
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None


class FakeBatches:
    def __init__(self, batch: AIAnalysisBatch | None) -> None:
        self.batch = batch
        self.processing_ids: list[int] = []
        self.processed_ids: list[int] = []
        self.failed: list[tuple[int, str, str]] = []

    async def mark_batch_processing(self, batch_id: int) -> None:
        self.processing_ids.append(batch_id)

    async def get_batch(self, batch_id: int) -> AIAnalysisBatch | None:
        return self.batch

    async def mark_batch_processed(self, batch_id: int) -> None:
        self.processed_ids.append(batch_id)
        if self.batch is not None:
            self.batch.status = "processed"

    async def mark_batch_failed(
        self,
        batch_id: int,
        error_message: str,
        *,
        error_type: str,
    ) -> None:
        self.failed.append((batch_id, error_message, error_type))
        if self.batch is not None:
            self.batch.status = "failed"


class FakeChannels:
    def __init__(self, rule_ids: list[int]) -> None:
        self.rule_ids = rule_ids
        self.touched: list[tuple[int, int, datetime]] = []

    async def list_rule_ids_for_channel(self, guild_id: int, channel_id: int) -> list[int]:
        return self.rule_ids

    async def touch_last_message_at(
        self,
        guild_id: int,
        channel_id: int,
        last_message_at: datetime,
    ) -> None:
        self.touched.append((guild_id, channel_id, last_message_at))


class FakeActions:
    def __init__(self, rules: list[object]) -> None:
        self.rules = rules
        self.requested_rule_ids: list[int] | None = None

    async def list_rules_with_actions_by_ids(
        self,
        guild_id: int,
        rule_ids: list[int],
    ) -> list[object]:
        self.requested_rule_ids = rule_ids
        return self.rules


class FakeProviders:
    def __init__(self, model_config: AIAnalysisModelConfig | None) -> None:
        self.model_config = model_config

    async def get_enabled_model_config(self, guild_id: int) -> AIAnalysisModelConfig | None:
        return self.model_config


class FakeRepository:
    def __init__(
        self,
        *,
        batch: AIAnalysisBatch | None,
        rule_ids: list[int] | None = None,
        rules: list[object] | None = None,
        model_config: AIAnalysisModelConfig | None = None,
    ) -> None:
        self.batches = FakeBatches(batch)
        self.channels = FakeChannels(rule_ids or [])
        self.actions = FakeActions(rules or [])
        self.providers = FakeProviders(model_config)


def _batch(*, end_message_at: datetime | None = None) -> AIAnalysisBatch:
    return AIAnalysisBatch(
        id=55,
        guild_id=123,
        channel_id=456,
        queue_name="ai-analysis-collection",
        end_message_at=end_message_at,
        message_count=1,
        status="pending",
    )


def _model() -> AIAnalysisModelConfig:
    return AIAnalysisModelConfig(
        id=1,
        guild_id=123,
        organization="OpenAI",
        model="gpt-test",
        api_key="secret",
    )


def _rule() -> AIAnalysisRuleConfig:
    return AIAnalysisRuleConfig(
        id=10,
        guild_id=123,
        rule_type="spam",
        violation_description="No spam",
        severity="medium",
    )


def _patch_worker_dependencies(monkeypatch, repository: FakeRepository) -> SimpleNamespace:
    recorder = SimpleNamespace(
        log_services=[],
        ai_services=[],
        action_calls=[],
    )

    class FakeLogService:
        def __init__(self, repository, client) -> None:
            self.events: list[tuple[str, dict]] = []
            recorder.log_services.append(self)

        async def batch_processing(self, batch) -> None:
            self.events.append(("batch_processing", {}))

        async def batch_sent_to_ai(self, batch, **kwargs) -> None:
            self.events.append(("batch_sent_to_ai", kwargs))

        async def batch_result_received(self, batch, **kwargs) -> None:
            self.events.append(("batch_result_received", kwargs))

        async def batch_actions_executed(self, batch, **kwargs) -> None:
            self.events.append(("batch_actions_executed", kwargs))

        async def batch_processed(self, batch) -> None:
            self.events.append(("batch_processed", {}))

        async def batch_failed(self, batch, **kwargs) -> None:
            self.events.append(("batch_failed", kwargs))

    class FakeAIAnalysisService:
        def __init__(self, *, model_config) -> None:
            self.model_config = model_config
            self.calls: list[tuple[dict, list[object]]] = []
            recorder.ai_services.append(self)

        async def ainvoke(self, payload, rules):
            self.calls.append((payload, rules))
            return AIAnalysisResult(
                summary=AIAnalysisSummary(
                    messages_analyzed=len(payload.get("messages", [])),
                    rules_evaluated=len(rules),
                    violations_identified=0,
                    clear_violations_found=False,
                ),
                violations=[],
            )

    monkeypatch.setattr(
        jobs,
        "get_settings",
        lambda: SimpleNamespace(
            database_url="postgresql://test",
            discord_token="token",
            langsmith_tracing=False,
        ),
    )
    monkeypatch.setattr(jobs, "Database", lambda database_url: FakeAsyncContext(object()))
    monkeypatch.setattr(
        jobs,
        "DiscordActionExecutor",
        lambda discord_token: FakeAsyncContext(object()),
    )
    monkeypatch.setattr(
        jobs.AiAnalysisRepository,
        "build",
        classmethod(lambda cls, database: repository),
    )
    monkeypatch.setattr(jobs, "RestDiscordLogClient", lambda executor: object())
    monkeypatch.setattr(jobs, "AIAnalysisLogService", FakeLogService)
    monkeypatch.setattr(jobs, "AIAnalysisService", FakeAIAnalysisService)

    async def fake_execute_violation_actions(**kwargs) -> None:
        recorder.action_calls.append(kwargs)

    monkeypatch.setattr(jobs, "execute_violation_actions", fake_execute_violation_actions)
    return recorder


@pytest.mark.asyncio
async def test_process_ai_analysis_batch_marks_processed_and_touches_channel_cursor(monkeypatch) -> None:
    end_message_at = datetime(2026, 7, 28, 12, 30, tzinfo=UTC)
    repository = FakeRepository(
        batch=_batch(end_message_at=end_message_at),
        rule_ids=[10],
        rules=[_rule()],
        model_config=_model(),
    )
    recorder = _patch_worker_dependencies(monkeypatch, repository)

    await jobs._process_ai_analysis_batch(
        55,
        {
            "guild_id": 123,
            "channel_id": 456,
            "messages": [{"id": 1, "author_id": 2, "content": "hello"}],
        },
    )

    assert repository.batches.processing_ids == [55]
    assert repository.batches.processed_ids == [55]
    assert repository.batches.failed == []
    assert repository.channels.touched == [(123, 456, end_message_at)]
    assert recorder.ai_services[0].calls[0][0]["batch_id"] == 55
    assert recorder.action_calls[0]["batch_id"] == 55
    assert recorder.action_calls[0]["payload"]["batch_id"] == 55
    event_names = {event for event, _ in recorder.log_services[0].events}
    assert {
        "batch_processing",
        "batch_sent_to_ai",
        "batch_result_received",
        "batch_actions_executed",
        "batch_processed",
    }.issubset(event_names)


@pytest.mark.asyncio
async def test_process_ai_analysis_batch_marks_failed_when_batch_is_missing(monkeypatch) -> None:
    repository = FakeRepository(batch=None)
    recorder = _patch_worker_dependencies(monkeypatch, repository)

    with pytest.raises(LookupError, match="Batch 55 nao encontrado"):
        await jobs._process_ai_analysis_batch(55, {"guild_id": 123, "channel_id": 456})

    assert repository.batches.processing_ids == [55]
    assert repository.batches.processed_ids == []
    assert repository.batches.failed == [
        (55, "Batch 55 nao encontrado para processamento.", "LookupError")
    ]
    failure_event = recorder.log_services[0].events[-1]
    assert failure_event[0] == "batch_failed"
    assert failure_event[1]["guild_id"] == 123
    assert failure_event[1]["channel_id"] == 456


@pytest.mark.asyncio
async def test_process_ai_analysis_batch_marks_failed_when_enabled_model_is_missing(monkeypatch) -> None:
    repository = FakeRepository(
        batch=_batch(),
        rule_ids=[10],
        rules=[_rule()],
        model_config=None,
    )
    recorder = _patch_worker_dependencies(monkeypatch, repository)

    with pytest.raises(ValueError, match="Nenhum modelo de IA ativo"):
        await jobs._process_ai_analysis_batch(55, {"messages": []})

    assert repository.batches.processed_ids == []
    assert repository.batches.failed == [
        (55, "Nenhum modelo de IA ativo configurado para guild=123.", "ValueError")
    ]
    assert recorder.ai_services == []


def test_is_rate_limit_error_detects_status_code_and_message() -> None:
    assert jobs._is_rate_limit_error(SimpleNamespace(status_code=429)) is True
    assert jobs._is_rate_limit_error(Exception("status code: 429")) is True
    assert jobs._is_rate_limit_error(SimpleNamespace(status_code=500)) is False
