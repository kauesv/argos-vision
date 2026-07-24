import discord

from domain.models import (
    AIAnalysisActionConfig,
    AIAnalysisLogChannelConfig,
    AIAnalysisModelConfig,
    AIAnalysisProviderConfig,
    AIAnalysisRuleAction,
    AIAnalysisRuleConfig,
)


def truncate_component_text(value: str, limit: int = 100) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def build_embed_field_value(
    lines: list[str],
    *,
    empty_message: str,
    limit: int = 1024,
) -> str:
    if not lines:
        return empty_message

    visible: list[str] = []
    remaining = len(lines)
    for line in lines:
        suffix = f"\n... e mais {remaining - 1} item(ns)" if remaining > 1 else ""
        candidate = "\n".join([*visible, line])
        if len(candidate + suffix) > limit:
            break
        visible.append(line)
        remaining -= 1

    if visible:
        value = "\n".join(visible)
        if remaining > 0:
            value += f"\n... e mais {remaining} item(ns)"
        return value

    first = lines[0]
    suffix = f"\n... e mais {len(lines) - 1} item(ns)" if len(lines) > 1 else ""
    return first[: limit - len(suffix) - 3] + "..." + suffix


def build_missing_required_setup_steps(status) -> list[str]:
    return status.missing_required_setup_steps


def build_log_lines(configs: list[AIAnalysisLogChannelConfig]) -> list[str]:
    return [f"<#{config.channel_id}> | tipo `{config.log_type}`" for config in configs]


def build_log_options(configs: list[AIAnalysisLogChannelConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=truncate_component_text(f"#{config.channel_id} | {config.log_type}"),
            value=f"{config.channel_id}:{config.log_type}",
            description=f"Canal {config.channel_id}",
        )
        for config in configs[:25]
    ]


def build_provider_lines(configs: list[AIAnalysisProviderConfig]) -> list[str]:
    return [
        f"`{config.id}` {config.organization}"
        for config in configs
    ]


def build_provider_options(configs: list[AIAnalysisProviderConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=truncate_component_text(config.organization),
            value=str(config.id),
            description=f"Provider {config.id}",
        )
        for config in configs[:25]
        if config.id is not None
    ]


def build_model_lines(configs: list[AIAnalysisModelConfig]) -> list[str]:
    return [
        f"`{config.id}` {config.organization}/{config.model} {'[ativa]' if config.is_enabled else '[inativa]'}"
        for config in configs
    ]


def build_model_options(configs: list[AIAnalysisModelConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=truncate_component_text(f"{config.organization} | {config.model}"),
            value=str(config.id),
            description="Ativa" if config.is_enabled else "Inativa",
        )
        for config in configs[:25]
        if config.id is not None
    ]


def build_action_lines(actions: list[AIAnalysisActionConfig]) -> list[str]:
    return [
        f"`{action.id}` {action.name}/{action.action_type} - {'ativa' if action.is_enabled else 'inativa'}"
        for action in actions
    ]


def build_action_options(actions: list[AIAnalysisActionConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=truncate_component_text(f"{action.name} | {action.action_type}"),
            value=str(action.id),
            description=f"Acao {action.id}",
        )
        for action in actions[:25]
        if action.id is not None
    ]


def build_rule_action_lines(rule_actions: list[AIAnalysisRuleAction]) -> list[str]:
    return [
        (
            f"`{item.rule_action.id}` regra `{item.rule_action.rule_id}` -> "
            f"acao `{item.action.id}` {item.action.name}/{item.action.action_type} "
            f"(ordem {item.rule_action.execution_order})"
        )
        for item in rule_actions
    ]


def build_rule_action_options(rule_actions: list[AIAnalysisRuleAction]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=truncate_component_text(
                f"{item.rule_action.rule_id} -> {item.action.name} | ordem {item.rule_action.execution_order}"
            ),
            value=str(item.rule_action.id),
            description=f"Vinculo {item.rule_action.id}",
        )
        for item in rule_actions[:25]
        if item.rule_action.id is not None
    ]


def build_rule_lines(rules: list[AIAnalysisRuleConfig]) -> list[str]:
    return [
        f"`{rule.id}` {rule.rule_type}/{rule.severity} - {rule.violation_description}"
        for rule in rules
    ]


def build_rule_options(rules: list[AIAnalysisRuleConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=truncate_component_text(f"{rule.rule_type} | {rule.severity}"),
            value=str(rule.id),
            description=f"Regra {rule.id}",
        )
        for rule in rules[:25]
        if rule.id is not None
    ]


def page_items(items: list, page: int, page_size: int = 25) -> list:
    start = page * page_size
    return items[start : start + page_size]


def build_rule_summary(
    rules: list[AIAnalysisRuleConfig],
    page: int,
) -> tuple[str, str, int, int]:
    pages_count = max(1, (len(rules) + 24) // 25)
    page = min(page, pages_count - 1)
    lines = build_rule_lines(page_items(rules, page))
    name = "Regras atuais"
    if pages_count > 1:
        name = f"Regras atuais (pagina {page + 1}/{pages_count})"
    return (
        name,
        build_embed_field_value(lines, empty_message="Nenhuma regra configurada."),
        page,
        pages_count,
    )
