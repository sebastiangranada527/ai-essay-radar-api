"""Orquesta una corrida del ranking (run.ts): prefiltro → triaje → evaluación profunda → Top 20 + reserva.

El triaje es barato y decide quién merece la evaluación profunda; esta última, la cara, se limita a los 30 mejores."""
import uuid
from collections.abc import Callable
from datetime import datetime

from errors import BusinessRuleError, NotFoundError
from prefilter import build_candidate_pool
from ranking import MAX_DEEP_EVALUATIONS, RANKING_THRESHOLD, TRIAGE_DEEP_THRESHOLD, build_top_ranking, score_essay, triage_score
from text import bogota_day, to_iso, utc_now

NO_CANDIDATES = "No hay ensayos candidatos para evaluar."
NO_RANKING = "Todavía no hay un ranking: ejecuta POST /ranking/runs."
CANDIDATE_LIMIT = 500


def _embedded(essay: dict) -> dict:
    """El ensayo dentro del snapshot es una foto: sin `status`, que cambia con las lecturas y se guarda aparte."""
    return {key: value for key, value in essay.items() if key != "status"}


class RankingService:
    def __init__(self, essays, ranking, interests, provider, clock: Callable[[], datetime] = utc_now):
        self.essays = essays
        self.ranking = ranking
        self.interests = interests
        self.provider = provider
        self.clock = clock

    def current_ranking(self) -> dict:
        snapshot = self.ranking.latest_snapshot()
        if snapshot is None:
            raise NotFoundError(NO_RANKING)
        return snapshot

    def list_runs(self, limit: int = 10) -> list[dict]:
        return self.ranking.recent_runs(limit)

    def _interest_inputs(self) -> list[dict]:
        return [{"name": i["name"], "weight": i["effective_weight"]} for i in self.interests.list(active_only=True)]

    def _triage(self, pool: list[dict], interests: list[dict]) -> tuple[list[dict], int, int]:
        """Devuelve (cola profunda, evaluados, errores). Se ordena antes de recortar: con un techo que muerde, un corte
        ciego por orden de llegada descartaría a los mejores por azar de la fecha."""
        queue, errors, triaged = [], 0, 0
        for essay in pool:
            try:
                payload = self.provider.evaluate("triage", essay, interests)
            except Exception:  # noqa: BLE001 - un ensayo que no se pudo evaluar no tumba la corrida
                errors += 1
                continue
            triaged += 1
            score = triage_score(payload)
            if score >= TRIAGE_DEEP_THRESHOLD:
                queue.append((score, essay))
        queue.sort(key=lambda item: (-item[0], item[1]["id"]))
        return [essay for _, essay in queue[:MAX_DEEP_EVALUATIONS]], triaged, errors

    def _deep(self, queue: list[dict], interests: list[dict], now: datetime) -> tuple[list[dict], int]:
        scored, errors = [], 0
        for essay in queue:
            try:
                scored.append(score_essay(essay, self.provider.evaluate("deep", essay, interests), now))
            except Exception:  # noqa: BLE001
                errors += 1
        return scored, errors

    def run_ranking(self) -> dict:
        now = self.clock()
        candidates = self.essays.candidates(CANDIDATE_LIMIT)
        pool = build_candidate_pool(candidates, now)
        if not pool["selected"]:
            raise BusinessRuleError(NO_CANDIDATES)
        run = self.ranking.create_run({
            "id": uuid.uuid4().hex, "status": "running", "provider": self.provider.name, "candidates": len(candidates),
            "excluded": len(pool["excluded"]), "selected": len(pool["selected"]), "triaged": 0, "deeply_evaluated": 0,
            "errors_count": 0, "started_at": to_iso(now), "completed_at": None,
        })
        interests = self._interest_inputs()
        queue, triaged, triage_errors = self._triage(pool["selected"], interests)
        scored, deep_errors = self._deep(queue, interests, now)
        previous = self.ranking.latest_snapshot()
        previous_positions = {e["essay"]["id"]: e["position"] for e in (previous or {}).get("entries", [])}
        entries = build_top_ranking(scored, previous_positions)
        self._save_snapshot(run, now, entries, scored)
        self._sync_statuses(candidates, entries)
        errors = triage_errors + deep_errors
        # como en el original: con algún error de evaluación la corrida queda «partial», no «completed»
        done = {"status": "partial" if errors else "completed", "triaged": triaged, "deeply_evaluated": len(scored),
                "ranked": len(entries), "errors_count": errors, "completed_at": to_iso(self.clock())}
        self.ranking.update_run(run["id"], done)
        return {**run, **done}

    def _save_snapshot(self, run: dict, now: datetime, entries: list[dict], scored: list[dict]) -> None:
        in_top = {e["essay"]["id"] for e in entries}
        reserve = sorted((s for s in scored if s["score"] >= RANKING_THRESHOLD and s["essay"]["id"] not in in_top),
                         key=lambda s: -s["score"])
        flat = [{**s, "essay": _embedded(s["essay"]), "position": 0, "previous_position": None, "movement": None} for s in reserve]
        top = [{**e, "essay": _embedded(e["essay"])} for e in entries]
        self.ranking.save_snapshot({"id": uuid.uuid4().hex, "run_id": run["id"], "day_key": bogota_day(now),
                                    "threshold": RANKING_THRESHOLD, "entries": top, "reserve": flat, "created_at": to_iso(now)})

    def _sync_statuses(self, candidates: list[dict], entries: list[dict]) -> None:
        """Los del Top pasan a `ranked`; los `ranked` que salieron vuelven a `candidate` para competir otra vez."""
        in_top = [e["essay"]["id"] for e in entries]
        stale = [c["id"] for c in candidates if c["status"] == "ranked" and c["id"] not in set(in_top)]
        self.essays.set_many_status(stale, "candidate")
        self.essays.set_many_status(in_top, "ranked")
