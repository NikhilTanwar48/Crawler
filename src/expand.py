from __future__ import annotations

from pathlib import Path
from typing import List

from src.extract import load_config


class QueryExpander:
    """Expands user search queries into EN + DE related job titles and keywords."""

    def __init__(self, config_path: str | Path = "config.yaml") -> None:
        cfg = load_config(config_path)
        self.synonyms: dict[str, List[str]] = cfg.get("synonyms", {})

    def expand(self, query: str) -> List[str]:
        q_clean = query.strip()
        if not q_clean:
            return []
        q_lower = q_clean.lower()
        terms: List[str] = [q_clean]

        for key, expansions in self.synonyms.items():
            if key in q_lower or q_lower in key:
                for term in expansions:
                    if term.lower() not in [t.lower() for t in terms]:
                        terms.append(term)
        return terms
