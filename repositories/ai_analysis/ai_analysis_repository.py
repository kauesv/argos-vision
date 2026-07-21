from dataclasses import dataclass

from database.connection import Database
from repositories.ai_analysis.action import ActionRepository
from repositories.ai_analysis.audit import AuditRepository
from repositories.ai_analysis.batch import BatchRepository
from repositories.ai_analysis.channel import ChannelRepository
from repositories.ai_analysis.provider import ProviderRepository
from repositories.ai_analysis.rule import RuleRepository
from repositories.guild import GuildRepository


@dataclass(frozen=True, slots=True)
class AiAnalysisRepository:
    """Composed repository bundle for AI analysis and guild persistence."""

    guilds: GuildRepository
    channels: ChannelRepository
    rules: RuleRepository
    actions: ActionRepository
    audits: AuditRepository
    providers: ProviderRepository
    batches: BatchRepository

    @classmethod
    def build(cls, database: Database) -> "AiAnalysisRepository":
        return cls(
            guilds=GuildRepository(database),
            channels=ChannelRepository(database),
            rules=RuleRepository(database),
            actions=ActionRepository(database),
            audits=AuditRepository(database),
            providers=ProviderRepository(database),
            batches=BatchRepository(database),
        )
