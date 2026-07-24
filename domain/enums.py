from enum import StrEnum


class LogType(StrEnum):
    FAILURE = "failure"
    MESSAGE_BATCHES = "message_batches"
    ACTION = "action"

class AIProvider(StrEnum):
    OPENAI = "OpenAI"
    GOOGLE = "Google"
    ANTHROPIC = "Anthropic"
    OLLAMA = "Ollama"

class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

class RuleActionType(StrEnum):
    BAN = "ban"
    KICK = "kick"
    ADD_ROLE = "add_role"
    REMOVE_ROLE = "remove_role"
    DELETE_VIOLATION_MESSAGES = "delete_violation_messages"
    NOTIFICATION = "notification"
    MUTE = "mute"

class RuleType(StrEnum):
    HARASSMENT = "harassment"
    HATE_SPEECH = "hate_speech"
    VIOLENCE = "violence"
    THREATS = "threats"
    BULLYING = "bullying"
    SEXUAL_CONTENT = "sexual_content"
    CHILD_SEXUAL_ABUSE = "child_sexual_abuse"
    NUDITY = "nudity"
    SELF_HARM = "self_harm"
    ILLEGAL_ACTIVITY = "illegal_activity"
    FRAUD = "fraud"
    SPAM = "spam"
    PERSONAL_INFORMATION = "personal_information"
    MALWARE = "malware"
    TERRORISM = "terrorism"
    GRAPHIC_VIOLENCE = "graphic_violence"
    DISCRIMINATION = "discrimination"
    OFFENSIVE_LANGUAGE = "offensive_language"
    IMPERSONATION = "impersonation"
    DECEPTIVE_CONTENT = "deceptive_content"
    DRUG_RELATED = "drug_related"
    MEDICAL_MISINFORMATION = "medical_misinformation"
    FINANCIAL_SCAM = "financial_scam"
    POLITICAL_MANIPULATION = "political_manipulation"
    OTHER = "other"
