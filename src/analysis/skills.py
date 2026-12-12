"""Canonical skill normalization, deterministic regex extraction, and DF counting."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

# Curated lowercase alias -> canonical skill name mapping (65+ variants).
SKILL_ALIASES: dict[str, str] = {
    # Programming languages
    "py": "Python",
    "python": "Python",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ecmascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "java": "Java",
    "c++": "C++",
    "cpp": "C++",
    "c#": "C#",
    "csharp": "C#",
    "go": "Go",
    "golang": "Go",
    "rust": "Rust",
    "scala": "Scala",
    ".net": ".NET",
    "dotnet": ".NET",
    # SQL & databases
    "sql": "SQL",
    "mysql": "MySQL",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "psql": "PostgreSQL",
    "t-sql": "T-SQL",
    "tsql": "T-SQL",
    "pl/sql": "PL/SQL",
    "sqlite": "SQLite",
    "oracle": "Oracle",
    "mongo": "MongoDB",
    "mongodb": "MongoDB",
    "redis": "Redis",
    "elasticsearch": "Elasticsearch",
    "dynamodb": "DynamoDB",
    # Data engineering, BI & ML/AI
    "snowflake": "Snowflake",
    "bigquery": "BigQuery",
    "google bigquery": "BigQuery",
    "redshift": "Redshift",
    "dbt": "dbt",
    "airflow": "Apache Airflow",
    "apache airflow": "Apache Airflow",
    "spark": "Apache Spark",
    "pyspark": "Apache Spark",
    "apache spark": "Apache Spark",
    "kafka": "Apache Kafka",
    "apache kafka": "Apache Kafka",
    "powerbi": "Power BI",
    "power bi": "Power BI",
    "power-bi": "Power BI",
    "tableau": "Tableau",
    "looker": "Looker",
    "excel": "Excel",
    "ms excel": "Excel",
    "microsoft excel": "Excel",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "sklearn": "Scikit-learn",
    "scikit-learn": "Scikit-learn",
    "scikit learn": "Scikit-learn",
    "tensorflow": "TensorFlow",
    "tf": "TensorFlow",
    "pytorch": "PyTorch",
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "dl": "Deep Learning",
    "deep learning": "Deep Learning",
    "nlp": "NLP",
    "natural language processing": "NLP",
    "llm": "LLMs",
    "llms": "LLMs",
    "large language models": "LLMs",
    "genai": "Generative AI",
    "generative ai": "Generative AI",
    "rag": "RAG",
    "langchain": "LangChain",
    "langgraph": "LangGraph",
    "etl": "ETL",
    "elt": "ELT",
    "statistics": "Statistics",
    "statistical analysis": "Statistics",
    "a/b testing": "A/B Testing",
    "ab testing": "A/B Testing",
    "data modeling": "Data Modeling",
    "data visualization": "Data Visualization",
    # Cloud, DevOps & Web frameworks
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "GCP",
    "google cloud": "GCP",
    "google cloud platform": "GCP",
    "azure": "Azure",
    "microsoft azure": "Azure",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "docker": "Docker",
    "terraform": "Terraform",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
    "git": "Git",
    "github": "GitHub",
    "gitlab": "GitLab",
    "linux": "Linux",
    "unix": "Unix",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "next": "Next.js",
    "nextjs": "Next.js",
    "next.js": "Next.js",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "spring": "Spring Boot",
    "spring boot": "Spring Boot",
    "graphql": "GraphQL",
    "rest": "REST APIs",
    "rest api": "REST APIs",
    "rest apis": "REST APIs",
    "restful": "REST APIs",
    "microservices": "Microservices",
    "jira": "JIRA",
    "agile": "Agile",
    "scrum": "Scrum",
}

# Short aliases that collide with common English prose words during fallback regex scans.
_REGEX_AMBIGUOUS_ALIASES: frozenset[str] = frozenset(
    {"go", "next", "rest", "spring", "tf", "ml", "dl", "py"}
)


def _build_regex_matchers() -> list[tuple[re.Pattern[str], str]]:
    """Precompile token-boundary regex patterns sorted longest-first."""
    candidates = [
        (alias, canonical)
        for alias, canonical in SKILL_ALIASES.items()
        if alias not in _REGEX_AMBIGUOUS_ALIASES
    ]
    candidates.sort(key=lambda pair: len(pair[0]), reverse=True)
    matchers: list[tuple[re.Pattern[str], str]] = []
    for alias, canonical in candidates:
        escaped = re.escape(alias)
        # Disallow '.' before non-dot aliases so '.js'/'.ts' suffixes (e.g., Node.js)
        # do not trigger 'js' -> JavaScript; allow symbols like C++, C#, .NET to match.
        left_boundary = "(?<![A-Za-z0-9_])" if alias.startswith(".") else "(?<![A-Za-z0-9_.])"
        right_boundary = "(?![A-Za-z0-9_+#])" if not alias.endswith(("+", "#")) else "(?![A-Za-z0-9_])"
        pattern = re.compile(rf"{left_boundary}{escaped}{right_boundary}", re.IGNORECASE)
        matchers.append((pattern, canonical))
    return matchers


_REGEX_MATCHERS: list[tuple[re.Pattern[str], str]] = _build_regex_matchers()


def canonicalize_skill(raw_skill: str) -> str:
    """Normalize a skill token into its canonical display name."""
    if not raw_skill:
        return ""
    cleaned = raw_skill.strip(" \t\r\n,;:'\"()[]{}/-")
    if cleaned.endswith("."):
        cleaned = cleaned.rstrip(".")
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return ""

    mapped = SKILL_ALIASES.get(cleaned.lower())
    if mapped:
        return mapped
    return cleaned.title() if cleaned.islower() and len(cleaned) > 3 else cleaned


def extract_skills_regex(text: str) -> list[str]:
    """Deterministically extract canonical skills from text using boundary regexes."""
    if not text or not text.strip():
        return []

    found: list[str] = []
    seen: set[str] = set()
    for pattern, canonical in _REGEX_MATCHERS:
        if canonical in seen:
            continue
        if pattern.search(text):
            seen.add(canonical)
            found.append(canonical)
    return found


def aggregate_skill_frequencies(
    batch_extractions: list[dict[str, Any]],
    total_postings: int,
    top_n: int = 15,
) -> list[dict[str, Any]]:
    """Compute document-frequency skill counts (at most 1 count per posting per skill)."""
    per_posting: dict[str, set[str]] = defaultdict(set)

    for entry in batch_extractions:
        if not isinstance(entry, dict):
            continue
        # Support either flat {"posting_id": ..., "skills": ...} or nested {"items": [...]}.
        items = entry.get("items") if isinstance(entry.get("items"), list) else [entry]
        for item in items:
            if not isinstance(item, dict):
                continue
            posting_id = str(item.get("posting_id") or "").strip()
            raw_skills = item.get("skills")
            if not posting_id or not isinstance(raw_skills, list):
                continue
            for raw in raw_skills:
                if not isinstance(raw, str):
                    continue
                canonical = canonicalize_skill(raw)
                if canonical:
                    per_posting[posting_id].add(canonical)

    df_counts: Counter[str] = Counter()
    for skill_set in per_posting.values():
        for skill in skill_set:
            df_counts[skill] += 1

    ordered = sorted(df_counts.items(), key=lambda pair: (-pair[1], pair[0]))[:top_n]
    return [
        {
            "skill": skill,
            "count": count,
            "pct_of_postings": round((count / total_postings) * 100.0, 1)
            if total_postings > 0
            else 0.0,
        }
        for skill, count in ordered
    ]
