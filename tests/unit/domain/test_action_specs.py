import pytest

from domain.action_specs import (
    DEFAULT_NOTIFICATION_TEMPLATE,
    guild_permissions_for_action,
    normalize_action_config,
    operation_label_for_action,
    required_permissions_for_action,
)


def test_normalize_ban_action_applies_defaults_and_clears_unrelated_fields() -> None:
    action = normalize_action_config(
        action_id=None,
        guild_id=123,
        name="  Banir  ",
        action_type="ban",
        duration_seconds=60,
        role_id=999,
        message_template="ignored",
        notification_delivery="dm",
    )

    assert action.name == "Banir"
    assert action.delete_message_seconds == 86400
    assert action.duration_seconds is None
    assert action.role_id is None
    assert action.message_template is None
    assert action.notification_delivery == "channel"


def test_normalize_role_action_requires_role_id() -> None:
    with pytest.raises(ValueError, match="role_id e obrigatorio"):
        normalize_action_config(
            action_id=None,
            guild_id=123,
            name="Cargo",
            action_type="add_role",
        )


def test_normalize_notification_action_uses_default_template_and_dm_permissions() -> None:
    action = normalize_action_config(
        action_id=7,
        guild_id=123,
        name="Aviso",
        action_type="notification",
        notification_delivery="dm",
    )

    assert action.message_template == DEFAULT_NOTIFICATION_TEMPLATE
    assert action.notification_delivery == "dm"
    assert required_permissions_for_action("notification", delivery="dm") == ()


def test_action_permission_helpers_return_expected_permissions() -> None:
    assert guild_permissions_for_action("kick") == ("kick_members",)
    assert required_permissions_for_action("delete_violation_messages") == (
        "view_channel",
        "read_message_history",
        "manage_messages",
    )
    assert operation_label_for_action("notification") == "enviar notificacao no canal"


def test_invalid_action_type_raises_clear_error() -> None:
    with pytest.raises(ValueError, match="Tipo de acao invalido"):
        required_permissions_for_action("unknown")
