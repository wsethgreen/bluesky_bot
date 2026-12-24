"""Team-focused operations over the NBA scoreboard (ESPN site API)."""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

from clients.nba_content_client import NbaContentClient
from clients.nba_live_client import NbaLiveClient
from config.settings import get_settings
from models.nba_content import NbaContentVideo
from models.nba_live import (
    NbaScheduleGame,
    NbaScoreboardResponse,
)
from models.nba_summary import NbaSummaryResponse
from utils.date import normalize_date


class NbaService:
    """Scoreboard lookup scoped to the configured team.

    The NBA counterpart of :class:`NhlService`: owns the live client plus
    the app-timezone ``today`` that drives game-day caching. ESPN's
    scoreboard day is Eastern, which matches the default app timezone
    (America/Toronto), so ``today`` and the feed's ``dates`` window
    always describe the same set of games.

    Also owns :class:`NbaContentClient` (the team-site video feed), which
    serves the pickable, DRM-free MP4 videos the bot could post.
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self.client = NbaLiveClient(base_url=self.settings.nba.site_api_base_url)
        self.content = NbaContentClient()

    @property
    def today(self) -> str:
        return (
            datetime.datetime.now(ZoneInfo(self.settings.app_timezone))
            .date()
            .isoformat()
        )

    async def close(self) -> None:
        await self.client.close()
        await self.content.close()

    async def get_scoreboard(
        self, day: str | datetime.date | None = None
    ) -> NbaScoreboardResponse:
        """The scoreboard for ``day`` (defaults to today in the app tz)."""
        return await self.client.get_scoreboard(
            normalize_date(day) if day is not None else self.today
        )

    async def get_team_game_on_date(
        self,
        date: str | datetime.date | None = None,
        team_abbreviation: str | None = None,
    ) -> NbaScheduleGame | None:
        """The configured team's game on ``date`` (defaults to today).

        Returns ``None`` when the team doesn't play that day.
        """
        team = (team_abbreviation or self.settings.nba.team_abbreviation).strip()
        if not team:
            raise ValueError(
                "team abbreviation is required "
                "(pass team_abbreviation or set NBA_TEAM_ABBREVIATION)"
            )
        day = normalize_date(date) if date is not None else self.today
        scoreboard = await self.get_scoreboard(day)
        return next((g for g in scoreboard.events if g.involves(team)), None)

    async def get_summary(self, event_id: int) -> NbaSummaryResponse:
        """The game summary for ``event_id`` (quarter scores + team leaders)."""
        return await self.client.get_summary(event_id)

    async def get_team_videos(
        self,
        *,
        count: int = 50,
        offset: int = 0,
        category: str | None = None,
    ) -> list[NbaContentVideo]:
        """One page of the configured team's site videos, newest first.

        ``category`` is a taxonomy slug passed to the upstream
        ``term-category`` filter (e.g. ``game-highlights``,
        ``gameday``, ``media-availability``); ``None`` returns every
        team video (highlights, pre/post-game pressers, misc).
        """
        page = await self.content.get_latest_videos(
            count=count, offset=offset, term_category=category
        )
        return page.results.items
