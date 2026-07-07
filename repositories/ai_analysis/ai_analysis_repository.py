from repositories.ai_analysis.audit import AuditRepository
from repositories.ai_analysis.channel import ChannelRepository
from repositories.guild import GuildRepository
from repositories.ai_analysis.platform import PlatformRepository
from repositories.ai_analysis.rule import RuleRepository


class AiAnalysisRepository(
    GuildRepository,
    ChannelRepository,
    RuleRepository,
    AuditRepository,
    PlatformRepository,
):
    """Facade that exposes the repository operations used by the application."""
