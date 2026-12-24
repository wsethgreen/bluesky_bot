import datetime

from db.models import Game
from db.models.team import NBA_TEAM_ID_OFFSET
from log.logger import get_logger
from models.nba_live import NbaGameStatus, NbaScheduleGame, NbaSeason
from models.nhl import NhlScheduleGame
from repos.games_repo import GamesRepo

logger = get_logger(__name__)


class GameService:
    def __init__(self, games_repo: GamesRepo) -> None:
        self.games_repo = games_repo

    @staticmethod
    def nba_season_code(year: int) -> int:
        """NHL-shaped season code from ESPN's season *end* year.

        ESPN labels the 2026-27 season ``2027``; the DB stores NHL-style
        ``20262027`` (start * 10000 + end) so both leagues' ``season``
        columns read the same way.
        """
        return (year - 1) * 10000 + year

    @staticmethod
    def nba_game_type_code(season: NbaSeason | None) -> int:
        """NHL-shaped game type: 1 preseason / 2 regular / 3 postseason.

        Mirrors the NHL stats API's ``gameTypeId`` numbering (2 = regular
        season, see docs/nhl-api.md); falls back to ESPN's own numeric
        ``season.type`` when the readable slug is absent, else 0.
        """
        if season is None:
            return 0
        slug = (season.slug or "").strip().lower()
        if slug == "preseason":
            return 1
        if slug == "regular-season":
            return 2
        if slug == "postseason":
            return 3
        return season.type or 0

    @staticmethod
    def map_nba_game_state(status: NbaGameStatus | None) -> str | None:
        """Stored ``Game.game_state`` for an ESPN status; ``None`` = unmapped.

        The column is shared across leagues, so ESPN's vocabulary maps into
        the states the NHL poller already stores: ``pre`` → FUTURE,
        ``in`` → LIVE, ``post`` → FINAL. A settled-but-unplayed game is
        detected from the human ``detail`` first ("Postponed" / "Canceled"),
        so it can never masquerade as FINAL. An unrecognized status returns
        ``None`` and the caller keeps the stored state rather than
        overwriting it with a guess.
        """
        if status is None or status.type is None:
            return None
        detail = (status.type.detail or status.type.short_detail or "").strip().upper()
        if "POSTPON" in detail:
            return "POSTPONED"
        if "CANCEL" in detail:
            return "CANCELED"
        state = (status.type.state or "").strip().lower()
        if state == "post":
            return "FINAL"
        if state == "in":
            return "LIVE"
        if state == "pre":
            return "FUTURE"
        return None

    @staticmethod
    def nba_team_row_id(espn_team_id: int) -> int:
        """`teams` primary key for an NBA team's ESPN id.

        Raises `ValueError` on an id that is already an NBA-row id (or
        nonsense), so a double-offset can never hide behind another lookup.
        """
        if not 0 < espn_team_id < NBA_TEAM_ID_OFFSET:
            raise ValueError(
                f"invalid ESPN team id {espn_team_id!r} "
                f"(expected 0 < id < {NBA_TEAM_ID_OFFSET})"
            )
        return NBA_TEAM_ID_OFFSET + espn_team_id

    def build_nba_game(self, game: NbaScheduleGame) -> Game:
        if not game.id:
            raise ValueError("Game ID cannot be None")

        home, away = game.home_competitor, game.away_competitor

        if not home or not home.team:
            raise ValueError("Home and away teams cannot be None")
        if not away or not away.team:
            raise ValueError("Away and home teams cannot be None")
        if not home.team.id:
            raise ValueError("Home team ID cannot be None")
        if not away.team.id:
            raise ValueError("Away team ID cannot be None")

        if game.date:
            start = datetime.datetime.fromisoformat(game.date)
            if start.tzinfo is None:
                start = start.replace(tzinfo=datetime.UTC)
        else:
            start = datetime.datetime.now(datetime.UTC)
        return Game(
            game_id=game.id,
            league="nba",
            season=self.nba_season_code(game.season.year)
            if game.season is not None and game.season.year
            else 0,
            game_type=self.nba_game_type_code(game.season),
            start_time=start,
            game_state=self.map_nba_game_state(game.game_status),
            game_schedule_state=None,  # ESPN has no schedule-state word
            away_team_id=self.nba_team_row_id(away.team.id),
            away_team_score=away.score,
            home_team_id=self.nba_team_row_id(home.team.id),
            home_team_score=home.score,
        )

    @staticmethod
    def build_nhl_game(game: NhlScheduleGame) -> Game:
        if not game.id:
            raise ValueError("Game ID cannot be None")
        if not game.away_team or not game.away_team.id:
            raise ValueError("Away Team ID cannot be None")
        if not game.home_team or not game.home_team.id:
            raise ValueError("Home Team ID cannot be None")

        if game.start_time_utc:
            start = datetime.datetime.fromisoformat(game.start_time_utc)
            if start.tzinfo is None:
                start = start.replace(tzinfo=datetime.UTC)
        else:
            start = datetime.datetime.now(datetime.UTC)
        return Game(
            game_id=game.id,
            league="nhl",
            season=game.season or 0,
            game_type=game.game_type or 0,
            start_time=start,
            game_state=game.game_state,
            game_schedule_state=game.game_schedule_state,
            away_team_id=game.away_team.id,
            away_team_score=game.away_team.score or 0,
            home_team_id=game.home_team.id,
            home_team_score=game.home_team.score or 0,
        )

    async def upsert_nhl_game(self, nhl_schedule_game: NhlScheduleGame) -> Game:
        game = self.build_nhl_game(nhl_schedule_game)
        return await self.games_repo.upsert_game(game)

    async def upsert_nba_game(self, nba_schedule_game: NbaScheduleGame) -> Game:
        game = self.build_nba_game(nba_schedule_game)
        return await self.games_repo.upsert_game(game)
