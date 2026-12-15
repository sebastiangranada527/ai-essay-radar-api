"""Siembra la base de práctica (MONGO_DB, por defecto radar_dev): usuarios, catálogo de fuentes, temáticas e índices.
  SEED_PASSWORD=… python src/seed.py            # lo básico
  SEED_PASSWORD=… python src/seed.py --demo     # además ingesta con los feeds de prueba y un ranking, para ver /ranking al instante
La clave de los usuarios no está en el repositorio: la define quien siembra (SEED_PASSWORD, en tu .env).
Solo corre en bases _dev (lo garantiza connection.py). Es idempotente: lo que ya existe no se duplica."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv  # noqa: E402

from auth import register_user  # noqa: E402
from connection import get_db  # noqa: E402
from decisions_repo import DecisionsRepo  # noqa: E402
from drafts_repo import DraftsRepo  # noqa: E402
from essays_repo import EssaysRepo  # noqa: E402
from evaluation import MockEvaluationProvider  # noqa: E402
from feeds import FixtureFeedClient  # noqa: E402
from interests_repo import InterestsRepo  # noqa: E402
from ranking_repo import RankingRepo  # noqa: E402
from ranking_service import RankingService  # noqa: E402
from reading_service import ReadingService  # noqa: E402
from runs_repo import RunsRepo  # noqa: E402
from sources_repo import SourcesRepo  # noqa: E402
from sources_service import SourcesService  # noqa: E402
from users_repo import UsersRepo  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
USERS = json.loads((ROOT / "data" / "seed_users.json").read_text(encoding="utf-8"))
FIXTURES = ROOT / "data" / "fixture_feeds"


def seed_users(db, password) -> int:
    repo = UsersRepo(db["users"])
    repo.ensure_indexes()
    created = 0
    for user in USERS:
        if repo.get_by_email(user["email"]) is None:
            register_user(repo, user["email"], password, user["role"])
            created += 1
    return created


def seed(db, password, demo=False) -> dict:
    sources, essays = SourcesRepo(db["sources"]), EssaysRepo(db["essays"])
    runs, interests = RunsRepo(db["ingestion_runs"]), InterestsRepo(db["interests"])
    ranking = RankingRepo(db["ranking_runs"], db["ranking_snapshots"])
    for repo in (sources, essays, runs, interests, ranking, DecisionsRepo(db["decisions"]), DraftsRepo(db["drafts"])):
        repo.ensure_indexes()
    summary = {"users": seed_users(db, password)}
    feed_client = FixtureFeedClient.from_directory(FIXTURES)
    summary["sources"] = SourcesService(sources, essays, runs, feed_client).seed_catalog()
    summary["interests"] = len(ReadingService(essays, ranking, DecisionsRepo(db["decisions"]), interests).ensure_default_interests())
    if demo:
        # solo las fuentes que tienen feed de prueba: las demás darían error con el cliente de fixtures
        ids = [d["id"] for url in feed_client.feeds if (d := sources.find_by_feed_url(url))]
        ingestion = SourcesService(sources, essays, runs, feed_client).run_ingestion(ids)
        summary["essays_created"] = ingestion["essays_created"]
        ranked = RankingService(essays, ranking, interests, MockEvaluationProvider()).run_ranking()
        summary["ranking_evaluated"] = ranked["deeply_evaluated"]
    return summary


def main():
    load_dotenv()
    password = os.environ.get("SEED_PASSWORD")
    if not password:
        sys.exit("Define SEED_PASSWORD (en tu .env) con la clave de los usuarios de práctica")
    db = get_db()
    summary = seed(db, password, demo="--demo" in sys.argv[1:])
    print(f"Base {db.name}: " + ", ".join(f"{key}={value}" for key, value in summary.items()))


if __name__ == "__main__":
    main()
