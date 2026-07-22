from discord import app_commands

from domain.enums import AIProvider, LogType, RuleActionType, RuleType, Severity
from infrastructure.queue.registry import list_queue_definitions


RULE_TYPE_CHOICES = [
    app_commands.Choice(name=rule_type.value, value=rule_type.value)
    for rule_type in RuleType
]

ACTION_CHOICES = [
    app_commands.Choice(name=action.value, value=action.value)
    for action in RuleActionType
]

NOTIFICATION_DELIVERY_CHOICES = [
    app_commands.Choice(name="dm", value="dm"),
    app_commands.Choice(name="channel", value="channel"),
]

LOG_TYPE_CHOICES = [
    app_commands.Choice(name=log_type.value, value=log_type.value)
    for log_type in LogType
]

SEVERITY_CHOICES = [
    app_commands.Choice(name=severity.value, value=severity.value)
    for severity in Severity
]

AI_PROVIDER_CHOICES = [
    app_commands.Choice(name=ai_provider.value, value=ai_provider.value)
    for ai_provider in AIProvider
]


def build_queue_choices() -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=definition.display_name, value=definition.queue_name)
        for definition in list_queue_definitions()
    ]
