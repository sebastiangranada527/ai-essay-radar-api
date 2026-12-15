from pymongo import DESCENDING

NO_ID = {"_id": 0}


class RankingRepo:
    """Colecciones ranking_runs (auditoría de cada corrida) y ranking_snapshots (el Top y su reserva)."""

    def __init__(self, runs_collection, snapshots_collection):
        self.runs = runs_collection
        self.snapshots = snapshots_collection

    def ensure_indexes(self):
        self.runs.create_index([("started_at", DESCENDING)], name="started_at")
        self.snapshots.create_index([("created_at", DESCENDING)], name="created_at")

    def create_run(self, doc):
        self.runs.insert_one(dict(doc))
        return doc

    def update_run(self, run_id, fields):
        self.runs.update_one({"id": run_id}, {"$set": fields})

    def recent_runs(self, limit=10):
        return list(self.runs.find({}, NO_ID).sort("started_at", DESCENDING).limit(limit))

    def save_snapshot(self, doc):
        self.snapshots.insert_one(dict(doc))
        return doc

    def latest_snapshot(self):
        return self.snapshots.find_one({}, NO_ID, sort=[("created_at", DESCENDING)])

    def replace_snapshot_entries(self, snapshot_id, entries, reserve):
        self.snapshots.update_one({"id": snapshot_id}, {"$set": {"entries": entries, "reserve": reserve}})
