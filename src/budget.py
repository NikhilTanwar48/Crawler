from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    # Fallback if python-dotenv is not installed in the current environment
    env_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    if os.path.exists(env_file):
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())


class BudgetExceededError(RuntimeError):
    """Raised when a paid Apify call would exceed the monthly budget."""


@dataclass
class BudgetGuard:
    store: JobStore
    max_budget_usd: float = float(os.getenv("MAX_BUDGET_USD", "3.00"))
    max_items: int = int(os.getenv("MAX_ITEMS", "50"))

    def spent_this_month(self) -> float:
        live = self._fetch_live_apify_spend()
        if live is not None:
            return live
        return self.store.get_monthly_spend()

    def _fetch_live_apify_spend(self) -> float | None:
        token = os.getenv("APIFY_TOKEN", "").strip()
        if not token:
            return None
        try:
            import requests
            r = requests.get(
                "https://api.apify.com/v2/users/me/usage/monthly",
                params={"token": token},
                timeout=5,
            )
            if r.status_code == 200:
                data = r.json().get("data", {})
                total = data.get("totalUsageCreditsUsdAfterVolumeDiscount") or data.get("totalUsageCreditsUsdBeforeVolumeDiscount")
                if total is not None:
                    return round(float(total), 2)
        except Exception:
            pass
        return None

    def remaining_usd(self) -> float:
        return max(0.0, round(self.max_budget_usd - self.spent_this_month(), 4))

    def check_or_raise(self, estimated_usd: float) -> None:
        if self.spent_this_month() + estimated_usd > self.max_budget_usd:
            raise BudgetExceededError(
                f"Estimated cost ${estimated_usd:.2f} would exceed monthly budget "
                f"(${self.spent_this_month():.2f} / ${self.max_budget_usd:.2f} spent)."
            )

    def record(self, source: str, actor_id: str, estimated_usd: float, actual_usd: float, items: int) -> None:
        self.store.log_budget(source, actor_id, estimated_usd, actual_usd, items)


def get_run_dataset_id(run: object) -> str:
    """Extract defaultDatasetId safely from dict or Run object."""
    if isinstance(run, dict):
        return str(run.get("defaultDatasetId") or run.get("default_dataset_id") or "")
    for attr in ("default_dataset_id", "defaultDatasetId"):
        if hasattr(run, attr):
            val = getattr(run, attr)
            if val:
                return str(val)
    if hasattr(run, "__dict__"):
        d = run.__dict__
        val = d.get("defaultDatasetId") or d.get("default_dataset_id")
        if val:
            return str(val)
    return ""


def get_run_cost(run: object, default_cost: float) -> float:
    """Extract usageTotalUsd safely from dict or Run object."""
    if isinstance(run, dict):
        val = run.get("usageTotalUsd") or run.get("usage_total_usd")
        if val is not None:
            return float(val)
    for attr in ("usage_total_usd", "usageTotalUsd"):
        if hasattr(run, attr):
            val = getattr(run, attr)
            if val is not None:
                return float(val)
    return float(default_cost)

