from dataclasses import dataclass

from domain.models import AIAnalysisActionConfig, RuleActionTypeValue


DEFAULT_NOTIFICATION_TEMPLATE = (
    "{user_mention}, sua mensagem violou a regra: {rule_description}"
)

BAN_DELETE_MESSAGE_SECONDS_DEFAULT = 86400
BAN_DELETE_MESSAGE_SECONDS_MIN = 0
BAN_DELETE_MESSAGE_SECONDS_MAX = 604800

MUTE_DURATION_SECONDS_DEFAULT = 3600
MUTE_DURATION_SECONDS_MIN = 1
MUTE_DURATION_SECONDS_MAX = 2419200

NOTIFICATION_DELIVERIES = ("dm", "channel")


@dataclass(frozen=True, slots=True)
class ActionSpec:
    action_type: RuleActionTypeValue
    operation_label: str
    guild_permissions: tuple[str, ...] = ()
    channel_permissions: tuple[str, ...] = ()
    requires_role: bool = False
    supports_channel_delivery_permissions: bool = False


ACTION_SPECS: dict[str, ActionSpec] = {
    "ban": ActionSpec(
        action_type="ban",
        operation_label="executar a acao ban",
        guild_permissions=("ban_members",),
    ),
    "kick": ActionSpec(
        action_type="kick",
        operation_label="executar a acao kick",
        guild_permissions=("kick_members",),
    ),
    "mute": ActionSpec(
        action_type="mute",
        operation_label="executar a acao mute",
        guild_permissions=("moderate_members",),
    ),
    "add_role": ActionSpec(
        action_type="add_role",
        operation_label="executar a acao add_role",
        guild_permissions=("manage_roles",),
        requires_role=True,
    ),
    "remove_role": ActionSpec(
        action_type="remove_role",
        operation_label="executar a acao remove_role",
        guild_permissions=("manage_roles",),
        requires_role=True,
    ),
    "delete_violation_messages": ActionSpec(
        action_type="delete_violation_messages",
        operation_label="apagar mensagens da violacao",
        channel_permissions=("view_channel", "read_message_history", "manage_messages"),
    ),
    "notification": ActionSpec(
        action_type="notification",
        operation_label="enviar notificacao",
        channel_permissions=("view_channel", "send_messages"),
        supports_channel_delivery_permissions=True,
    ),
}


def get_action_spec(action_type: str) -> ActionSpec:
    try:
        return ACTION_SPECS[action_type]
    except KeyError as exc:
        raise ValueError(f"Tipo de acao invalido: {action_type}.") from exc


def operation_label_for_action(action_type: str, *, delivery: str = "channel") -> str:
    if action_type == "notification" and delivery == "channel":
        return "enviar notificacao no canal"
    return get_action_spec(action_type).operation_label


def guild_permissions_for_action(action_type: str) -> tuple[str, ...]:
    return get_action_spec(action_type).guild_permissions


def required_permissions_for_action(
    action_type: str,
    *,
    delivery: str = "channel",
) -> tuple[str, ...]:
    spec = get_action_spec(action_type)
    if (
        spec.supports_channel_delivery_permissions
        and action_type == "notification"
        and delivery != "channel"
    ):
        return ()
    return spec.channel_permissions or spec.guild_permissions


def normalize_action_config(
    *,
    action_id: int | None,
    guild_id: int,
    name: str,
    action_type: str,
    delete_message_seconds: int | None = None,
    duration_seconds: int | None = None,
    role_id: int | None = None,
    message_template: str | None = None,
    notification_delivery: str = "channel",
    is_enabled: bool = True,
) -> AIAnalysisActionConfig:
    name = name.strip()
    if not name:
        raise ValueError("O nome da acao nao pode ser vazio.")

    get_action_spec(action_type)

    if action_type == "ban":
        delete_message_seconds = (
            BAN_DELETE_MESSAGE_SECONDS_DEFAULT
            if delete_message_seconds is None
            else delete_message_seconds
        )
        if not BAN_DELETE_MESSAGE_SECONDS_MIN <= delete_message_seconds <= BAN_DELETE_MESSAGE_SECONDS_MAX:
            raise ValueError(
                "delete_message_seconds deve estar entre "
                f"{BAN_DELETE_MESSAGE_SECONDS_MIN} e {BAN_DELETE_MESSAGE_SECONDS_MAX}."
            )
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
        duration_seconds = (
            MUTE_DURATION_SECONDS_DEFAULT
            if duration_seconds is None
            else duration_seconds
        )
        if not MUTE_DURATION_SECONDS_MIN <= duration_seconds <= MUTE_DURATION_SECONDS_MAX:
            raise ValueError(
                "duration_seconds deve estar entre "
                f"{MUTE_DURATION_SECONDS_MIN} e {MUTE_DURATION_SECONDS_MAX}."
            )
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
        message_template = (message_template or DEFAULT_NOTIFICATION_TEMPLATE).strip()
        if not message_template:
            raise ValueError("message_template nao pode ser vazio para notification.")
        if notification_delivery not in NOTIFICATION_DELIVERIES:
            raise ValueError("notification_delivery deve ser `dm` ou `channel`.")
        delete_message_seconds = None
        duration_seconds = None
        role_id = None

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
