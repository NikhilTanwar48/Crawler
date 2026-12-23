from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

try:
    from langdetect import detect
except ImportError:
    detect = None

from src.normalize import JobPosting


def load_config(config_path: str | Path = "config.yaml") -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


class JobExtractor:
    """Config-driven extractor for skills, German level, employment type, and role family."""

    def __init__(self, config_path: str | Path = "config.yaml") -> None:
        self.config = load_config(config_path)
        self.skills_cfg: Dict[str, dict] = self.config.get("skills", {})
        self.german_cfg: Dict[str, List[str]] = self.config.get("german_phrases", {})
        self._skill_patterns: Dict[str, List[re.Pattern]] = {}
        for canonical, meta in self.skills_cfg.items():
            aliases = meta.get("aliases", [canonical.lower()])
            patterns = []
            for alias in aliases:
                escaped = re.escape(alias)
                patterns.append(re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE))
            self._skill_patterns[canonical] = patterns

    def detect_language(self, text: str) -> str:
        if not text or len(text.strip()) < 20 or detect is None:
            return ""
        try:
            return detect(text)
        except Exception:
            return ""

    def extract_german_level(self, text: str) -> Tuple[str, bool | None]:
        t = text.lower()
        for phrase in self.german_cfg.get("none_english_ok", []):
            if phrase in t:
                return "none / English OK", True
        for phrase in self.german_cfg.get("fluent", []):
            if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", t):
                return "fluent (C1+)", False
        for phrase in self.german_cfg.get("business", []):
            if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", t):
                return "business (B2)", False
        for phrase in self.german_cfg.get("basic", []):
            if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", t):
                return "basic (A2-B1)", True
        lang = self.detect_language(text)
        if lang == "en":
            return "none / English OK", True
        return "", None

    def extract_employment_type(self, title: str, text: str) -> str:
        combined = f"{title} {text}".lower()
        if any(k in combined for k in ["werkstudent", "working student", "studentische hilfskraft"]):
            return "Werkstudent"
        if any(k in combined for k in ["praktikum", "internship", "intern "]):
            return "Praktikum"
        if any(k in combined for k in ["abschlussarbeit", "masterarbeit", "bachelorarbeit", "thesis"]):
            return "Abschlussarbeit"
        if "junior" in combined or "entry level" in combined or "berufseinsteiger" in combined:
            return "Junior"
        if "senior" in combined or "lead " in combined or "principal" in combined:
            return "Senior"
        return ""

    def extract_role_family(self, title: str, text: str = "") -> str:
        t = title.lower()
        if any(k in t for k in ["bi ", "business intelligence", "power bi", "tableau", "reporting"]):
            return "BI Analyst"
        if any(k in t for k in ["data analyst", "datenanalyst", "analytics", "business analyst"]):
            return "Data Analyst"
        if any(k in t for k in ["data engineer", "etl", "databricks", "big data"]):
            return "Data Engineer"
        if any(k in t for k in ["ml engineer", "machine learning", "ai engineer", "deep learning", "mlops"]):
            return "ML Engineer"
        if any(k in t for k in ["data scientist", "applied scientist"]):
            return "Data Scientist"
        return "Other"

    def split_required_nice(self, text: str) -> Tuple[str, str]:
        """Split description into required vs nice-to-have sections."""
        nice_markers = [
            r"wünschenswert",
            r"nice to have",
            r"von vorteil",
            r"plus:",
            r"bonus",
            r"idealerweise",
        ]
        pattern = re.compile(r"(" + "|".join(nice_markers) + r")", re.IGNORECASE)
        match = pattern.search(text)
        if not match:
            return text, ""
        idx = match.start()
        return text[:idx], text[idx:]

    def extract_skills(self, text: str) -> Tuple[List[str], List[str]]:
        req_text, nice_text = self.split_required_nice(text)
        req_skills: List[str] = []
        nice_skills: List[str] = []

        for canonical, patterns in self._skill_patterns.items():
            in_req = any(p.search(req_text) for p in patterns)
            in_nice = any(p.search(nice_text) for p in patterns) if nice_text else False
            if in_req:
                req_skills.append(canonical)
            elif in_nice:
                nice_skills.append(canonical)
        return sorted(req_skills), sorted(nice_skills)

    def enrich_posting(self, posting: JobPosting) -> JobPosting:
        text = posting.description_text or ""
        if not posting.language_of_posting:
            posting.language_of_posting = self.detect_language(text)
        if not posting.german_level:
            lvl, en_ok = self.extract_german_level(text)
            posting.german_level = lvl
            if posting.english_ok is None:
                posting.english_ok = en_ok
        if not posting.employment_type:
            posting.employment_type = self.extract_employment_type(posting.title, text)
        if not posting.role_family:
            posting.role_family = self.extract_role_family(posting.title, text)
        if not posting.skills_required and not posting.skills_nice:
            req, nice = self.extract_skills(text)
            posting.skills_required = req
            posting.skills_nice = nice
        return posting

    def find_unmatched_terms(self, postings: List[JobPosting], top_n: int = 30) -> List[Tuple[str, int]]:
        """List frequent capitalized terms not in the skill taxonomy."""
        known = {k.lower() for k in self.skills_cfg}
        for meta in self.skills_cfg.values():
            for a in meta.get("aliases", []):
                known.add(a.lower())

        counter: Counter = Counter()
        for p in postings:
            tokens = re.findall(r"\b[A-Z][A-Za-z0-9\+\#\.\-]{2,}\b", p.description_text or "")
            for tok in tokens:
                if tok.lower() not in known:
                    counter[tok] += 1
        return counter.most_common(top_n)
