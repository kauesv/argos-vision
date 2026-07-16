from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SetupMutationGuard:
    allowed: bool
    message: str | None = None


@dataclass(frozen=True, slots=True)
class AIAnalysisSetupStatus:
    guild_id: int
    guild_enabled: bool
    ai_analysis_enabled: bool
    watched_channels_count: int
    platforms_count: int
    enabled_platforms_count: int
    rules_count: int

    @property
    def has_watched_channel(self) -> bool:
        return self.watched_channels_count > 0

    @property
    def has_enabled_platform(self) -> bool:
        return self.enabled_platforms_count > 0

    @property
    def has_rules(self) -> bool:
        return self.rules_count > 0

    @property
    def completed_required_steps(self) -> int:
        return sum(
            (
                self.has_watched_channel,
                self.has_enabled_platform,
                self.has_rules,
            )
        )

    @property
    def total_required_steps(self) -> int:
        return 3

    @property
    def is_ready(self) -> bool:
        return (
            self.guild_enabled
            and self.ai_analysis_enabled
            and self.completed_required_steps == self.total_required_steps
        )

    @property
    def is_service_active(self) -> bool:
        return self.guild_enabled and self.ai_analysis_enabled

    @property
    def missing_steps(self) -> list[str]:
        steps: list[str] = []
        if not self.guild_enabled:
            steps.append("Guild desativada no sistema")
            return steps
        if not self.ai_analysis_enabled:
            steps.append("Ativar o servico de analise por IA")
            return steps
        if not self.has_watched_channel:
            steps.append("Definir ao menos um canal monitorado")
        if not self.has_enabled_platform:
            steps.append("Ativar uma plataforma de IA")
        if not self.has_rules:
            steps.append("Criar ao menos uma regra")
        return steps

    @property
    def progress_label(self) -> str:
        return f"{self.completed_required_steps}/{self.total_required_steps}"


@dataclass(frozen=True, slots=True)
class AIAnalysisSettingsSnapshot:
    guild_name: str
    guild_status_label: str
    service_status_label: str
    checklist_lines: list[str]
    watched_channels: list[str]
    log_channels: list[str]
    platforms: list[str]
    rules: list[str]
    setup_summary: str
    status_label: str
    progress_label: str
    next_steps: list[str]
