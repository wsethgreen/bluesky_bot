from db.models import Team
from db.models.team import nba_team_row_id
from log.logger import get_logger
from models.nhl_stats import NhlStatsTeam
from repos.teams_repo import TeamsRepo

logger = get_logger(__name__)


class TeamService:
    def __init__(self, teams_repo: TeamsRepo) -> None:
        self.teams_repo = teams_repo

    @staticmethod
    def build_nhl_team_from_stats(stats: NhlStatsTeam) -> Team:
        """Build an NHL row from a Stats API entry.

        Raises `ValueError` when there is nothing to store (missing entry/id).
        """
        if stats.id is None:
            logger.error("No team id provided")
            raise ValueError("No team id provided")
        return Team(
            id=stats.id,
            league="nhl",
            franchise_id=stats.franchise_id or 0,
            full_name=stats.full_name or "",
            league_id=stats.league_id or 0,
            raw_tri_code=stats.raw_tri_code or "",
            tri_code=stats.tri_code or "",
        )

    @staticmethod
    def build_nba_team(team_id: int, display_name: str, tri_code: str) -> Team:
        return Team(
            id=nba_team_row_id(team_id),
            league="nba",
            franchise_id=0,
            full_name=display_name or "",
            league_id=0,
            raw_tri_code=tri_code,
            tri_code=tri_code,
        )

    async def upsert_nba_team(
        self, team_id: int, display_name: str, tri_code: str
    ) -> Team:
        team = self.build_nba_team(team_id, display_name, tri_code)
        return await self.teams_repo.upsert_team(team)

    async def upsert_nhl_team(self, nhl_stats_team: NhlStatsTeam) -> None:
        team = self.build_nhl_team_from_stats(nhl_stats_team)
        await self.teams_repo.upsert_team(team)
