from datetime import UTC, datetime, timedelta

from taskiq import AsyncTaskiqDecoratedTask

from broker.scheduler import redis_schedule_source, schedule_task_by_time
from db.models import Game
from log.logger import get_logger
from repos.games_repo import GamesRepo

logger = get_logger(__name__)
FINISHED = {"final", "off", "postponed", "canceled"}


class TaskService:
    def __init__(self, games_repo: GamesRepo) -> None:
        self.games_repo = games_repo

    @staticmethod
    def needs_tracking(game: Game) -> bool:
        """True when the game hasn't started tracking and isn't already over."""
        return (
            game.game_state or ""
        ).lower() not in FINISHED and not game.poll_schedule_id

    async def schedule_tracking(
        self,
        game: Game,
        tracking_task: AsyncTaskiqDecoratedTask,
    ) -> None:
        """(Re)arm the timer that starts live polling at game time."""
        if game.start_schedule_id:  # replace a timer from an earlier sync
            logger.info(
                "Replacing tracking timer",
                game_id=game.game_id,
                old_schedule_id=game.start_schedule_id,
            )
            await redis_schedule_source.delete_schedule(game.start_schedule_id)

        run_at = max(game.start_time, datetime.now(UTC) + timedelta(seconds=5))
        schedule_id = await schedule_task_by_time(tracking_task, run_at, game.game_id)
        await self.games_repo.set_start_schedule_id(game.game_id, schedule_id)
        logger.info(
            "Tracking scheduled",
            game_id=game.game_id,
            league=game.league,
            away_team_id=game.away_team_id,
            home_team_id=game.home_team_id,
            run_at=run_at.isoformat(),
            schedule_id=schedule_id,
        )
