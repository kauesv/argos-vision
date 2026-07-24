from string import Formatter


NOTIFICATION_TEMPLATE_TAGS: tuple[str, ...] = (
    "guild_id",
    "guild_name",
    "user_id",
    "user_name",
    "user_mention",
    "channel_id",
    "channel_mention",
    "message_id",
    "message_content",
    "message_ids",
    "violation_messages_count",
    "rule_id",
    "rule_type",
    "rule_description",
    "severity",
    "rationale",
    "reason",
)


class ModerationActionError(RuntimeError):
    pass


def format_notification_template_tags() -> str:
    tags = ", ".join(f"`{{{tag}}}`" for tag in NOTIFICATION_TEMPLATE_TAGS)
    return f"Tags disponiveis para notification: {tags}."


def validate_notification_template(template: str) -> None:
    try:
        invalid_tags: set[str] = set()
        for _, field_name, format_spec, conversion in Formatter().parse(template):
            if not field_name:
                continue
            if field_name not in NOTIFICATION_TEMPLATE_TAGS:
                invalid_tags.add(field_name)
            if format_spec or conversion:
                raise ModerationActionError(
                    "Template de notification aceita apenas tags simples como `{user_mention}`."
                )
    except ValueError as exc:
        raise ModerationActionError("Template de notification invalido.") from exc

    if invalid_tags:
        tags = ", ".join(f"`{{{tag}}}`" for tag in sorted(invalid_tags))
        raise ModerationActionError(f"Template usa tag desconhecida: {tags}.")
