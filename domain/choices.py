from discord import app_commands
from domain.enums import LogType, RuleActionType, RuleType, AIProvider, Severity


RULE_TYPE_CHOICES = [
    app_commands.Choice(name=rule_type.value, value=rule_type.value)
    for rule_type in RuleType
]

ACTION_CHOICES = [
    app_commands.Choice(name=action.value, value=action.value)
    for action in RuleActionType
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