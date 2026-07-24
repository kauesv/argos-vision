from pydantic import BaseModel, Field


class AIAnalysisViolationMessage(BaseModel):
    message_id: int = Field(
        description=(
            "Exact ID of a Discord message that clearly violated the configured "
            "rule for this user in this batch."
        )
    )
    message_content: str = Field(
        description=(
            "Exact content of the matched Discord message, copied "
            "without modification."
        )
    )


class AIAnalysisViolation(BaseModel):
    messages: list[AIAnalysisViolationMessage] = Field(
        min_length=1,
        description=(
            "All Discord messages from this user in the batch that clearly "
            "violated this configured rule. Include every clear matching message "
            "for the unique (user_id, rule_id) violation."
        ),
    )
    user_id: int = Field(
        description="Exact author_id of the user who violated the configured rule."
    )
    rule_id: int = Field(
        description="Exact ID of the configured rule that was violated."
    )
    rule_type: str = Field(
        description="Exact rule_type copied from the matched configured rule."
    )
    violation_description: str = Field(
        description="Exact violation_description copied from the matched configured rule."
    )
    severity: str = Field(
        description="Exact severity copied from the matched configured rule."
    )
    rationale: str = Field(
        description=(
            "Short, objective explanation identifying the observable evidence "
            "that makes the included messages violate the matched configured rule."
        )
    )

    @property
    def message_id(self) -> int:
        return self.messages[0].message_id

    @property
    def message_content(self) -> str:
        return self.messages[0].message_content

    @property
    def message_ids(self) -> list[int]:
        seen: set[int] = set()
        ids: list[int] = []
        for message in self.messages:
            if message.message_id in seen:
                continue
            seen.add(message.message_id)
            ids.append(message.message_id)
        return ids


class AIAnalysisSummary(BaseModel):
    messages_analyzed: int = Field(
        ge=0,
        description="Number of Discord messages analyzed in the batch.",
    )
    rules_evaluated: int = Field(
        ge=0,
        description="Number of configured moderation rules evaluated.",
    )
    violations_identified: int = Field(
        ge=0,
        description="Number of violations identified in the batch.",
    )
    clear_violations_found: bool = Field(
        description="Whether at least one clear configured-rule violation was found.",
    )


class AIAnalysisResult(BaseModel):
    summary: AIAnalysisSummary = Field(
        description=(
            "Structured factual summary with analyzed message count, evaluated "
            "rule count, violation count, and whether any clear violation was found."
        )
    )
    violations: list[AIAnalysisViolation] = Field(
        default_factory=list,
        description=(
            "All deduplicated violations found across every configured rule "
            "and every analyzed user. Include at most one violation for each "
            "unique (user_id, rule_id) pair in the batch, with all matching "
            "messages included in that violation."
        ),
    )
