"""Run-scoped checkpoints for the single-process synthetic evaluator."""
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path

RESULTS = Path("data/results")


def write_json(path, value):
    """Keep the previous complete file until serialization succeeds."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, allow_nan=False, indent=2))
    tmp.replace(path)


class Checkpoint:
    def __init__(self, registration):
        self.directory = RESULTS / "runs" / registration["run_id"]
        self.path = self.directory / "checkpoint.json"
        self.data = (json.loads(self.path.read_text()) if self.path.exists()
                     else {"charged": 0, "rows": [], "private_means": {}, "private_judges": {}})
        try:
            self.budget = Decimal(os.environ.get("ACME_MAX_COST_USD", "50"))
        except InvalidOperation:
            raise SystemExit("expected numeric ACME_MAX_COST_USD") from None
        if not self.budget.is_finite() or self.budget < 0:
            raise SystemExit("ACME_MAX_COST_USD must be finite and nonnegative")

    def reserve(self, count=1):
        # The fixture models one cent per attempt including judging.
        # Charge before calling so an interrupted batch cannot reset its spend.
        total = self.data["charged"] + count
        if Decimal(total) / 100 > self.budget:
            raise SystemExit("cost cap reached before scoring the next batch")
        self.data["charged"] = total
        self.save()

    def save(self):
        write_json(self.path, self.data)
