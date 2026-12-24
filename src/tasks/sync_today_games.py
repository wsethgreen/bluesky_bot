from broker.broker import broker
from db.session import AsyncDBSession
from log.logger import get_logger
from repos.games_repo import GamesRepo
from repos.teams_repo import TeamsRepo
from services.game_service import GameService
from services.nba_service import NbaService
from services.nhl_service import NhlService
from services.task_service import TaskService
from services.team_service import TeamService
from tasks.start_task import start_nba_game_tracking, start_nhl_game_tracking
from utils.date import today_date

logger = get_logger(__name__)
SYNC_SCHEDULE = [{"cron": "0 9,13,17 * * *", "cron_offset": "America/New_York"}]


@broker.task(task_name="sync_today_nhl_games", schedule=SYNC_SCHEDULE)
async def sync_today_nhl_games() -> None:
    today = today_date()
    nhl_service = NhlService()
    try:
        scheduled = await nhl_service.get_team_game_on_date(today)
        if scheduled is None:
            logger.info("No NHL game today", date=today.isoformat())
            return

        logger.info(
            "Found NHL game",
            date=f"{today.month}/{today.day}/{today.year}",
            game_id=scheduled.id,
            home_team=scheduled.home_team.abbrev,
            away_team=scheduled.away_team.abbrev,
        )

        async with AsyncDBSession() as session:
            teams_repo = TeamsRepo(session)
            games_repo = GamesRepo(session)
            team_service = TeamService(teams_repo)
            game_service = GameService(games_repo)
            task_service = TaskService(games_repo)

            for team in (scheduled.home_team, scheduled.away_team):
                if team is None or team.id is None:
                    logger.warning("No team to track", date=today.isoformat())
                    continue

                stats = await nhl_service.get_team(team.id)
                if stats is not None:
                    await team_service.upsert_nhl_team(stats)

            await session.flush()

            game = await game_service.upsert_nhl_game(scheduled)
            await session.commit()
            if not task_service.needs_tracking(game):
                logger.info(
                    "Tracking skipped",
                    game_id=game.game_id,
                    league=game.league,
                    game_state=game.game_state,
                    poll_schedule_id=game.poll_schedule_id,
                )
                return

            await task_service.schedule_tracking(game, start_nhl_game_tracking)
            await session.commit()
    except Exception:
        logger.exception("sync_today_nhl_games failed")
        raise
    finally:
        await nhl_service.close()


@broker.task(task_name="sync_today_nba_games", schedule=SYNC_SCHEDULE)
async def sync_today_nba_games() -> None:
    today = today_date()
    nba_service = NbaService()
    try:
        scheduled = await nba_service.get_team_game_on_date(today)
        if scheduled is None:
            logger.info("No NBA game today", date=today.isoformat())
            return
        logger.info(
            "Found NBA game",
            date=f"{today.month}/{today.day}/{today.year}",
            game_id=scheduled.id,
            home_team=scheduled.home_competitor.team,
            away_team=scheduled.away_competitor.team,
        )

        async with AsyncDBSession() as session:
            teams_repo = TeamsRepo(session)
            games_repo = GamesRepo(session)
            team_service = TeamService(teams_repo)
            game_service = GameService(games_repo)
            task_service = TaskService(games_repo)

            for comp in (scheduled.home_competitor, scheduled.away_competitor):
                info = comp.team if comp else None
                if info is None or info.id is None or not info.abbreviation:
                    continue
                await team_service.upsert_nba_team(
                    team_id=info.id,
                    display_name=info.display_name or "",
                    tri_code=info.abbreviation,
                )

            await session.flush()  # teams before the games FK insert

            game = await game_service.upsert_nba_game(scheduled)

            await session.commit()

            if not task_service.needs_tracking(game):
                logger.info(
                    "Tracking skipped",
                    game_id=game.game_id,
                    league=game.league,
                    game_state=game.game_state,
                    poll_schedule_id=game.poll_schedule_id,
                )
                return

            await task_service.schedule_tracking(game, start_nba_game_tracking)
            await session.commit()
    except Exception:
        logger.exception("sync_today_nba_games failed")
        raise
    finally:
        await nba_service.close()
