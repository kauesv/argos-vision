from bot_discord.features.ai_analysis.application.dto import AIAnalysisSetupStatus


def test_setup_status_reports_ready_when_all_required_steps_are_complete() -> None:
    status = AIAnalysisSetupStatus(
        guild_id=123,
        guild_enabled=True,
        ai_analysis_enabled=True,
        watched_channels_count=1,
        channel_rule_links_count=1,
        models_count=2,
        enabled_models_count=1,
        rules_count=3,
    )

    assert status.completed_required_steps == 3
    assert status.total_required_steps == 3
    assert status.progress_label == "3/3"
    assert status.is_ready is True
    assert status.missing_steps == []


def test_setup_status_reports_guild_disabled_before_setup_steps() -> None:
    status = AIAnalysisSetupStatus(
        guild_id=123,
        guild_enabled=False,
        ai_analysis_enabled=True,
        watched_channels_count=0,
        channel_rule_links_count=0,
        models_count=0,
        enabled_models_count=0,
        rules_count=0,
    )

    assert status.is_ready is False
    assert status.missing_steps == ["Guild desativada no sistema"]


def test_setup_status_requires_channel_rule_link_for_watched_channel_step() -> None:
    status = AIAnalysisSetupStatus(
        guild_id=123,
        guild_enabled=True,
        ai_analysis_enabled=True,
        watched_channels_count=1,
        channel_rule_links_count=0,
        models_count=1,
        enabled_models_count=1,
        rules_count=1,
    )

    assert status.has_watched_channel is False
    assert status.missing_required_setup_steps == [
        "Definir ao menos um canal monitorado com regra"
    ]
