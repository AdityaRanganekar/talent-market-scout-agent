"""Deterministic two-stage posting deduplication."""

from __future__ import annotations

import hashlib
import re
from typing import Any


def _normalize_text(value: Any) -> str:
    """Lowercase, strip punctuation, and collapse whitespace for content hashing."""
    if not value:
        return ""
    cleaned = re.sub(r"[^\w\s]", " ", str(value).lower())
    return " ".join(cleaned.split())


def deduplicate_postings(
    postings: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Deduplicate normalized postings by (source, id) and cross-source content hash.

    Preserves input order. Drops postings with completely empty title and description,
    same-provider duplicate IDs, and cross-provider duplicates matching normalized
    ``title|company|location`` SHA-256 signatures.
    """
    unique_postings: list[dict[str, Any]] = []
    seen_provider_ids: set[tuple[str, str]] = set()
    seen_content_hashes: set[str] = set()
    removed_count = 0

    for posting in postings:
        if not isinstance(posting, dict):
            removed_count += 1
            continue

        title = str(posting.get("title") or "").strip()
        description = str(posting.get("description") or "").strip()
        if not title and not description:
            removed_count += 1
            continue

        source = str(posting.get("source") or "").strip().lower()
        posting_id = str(posting.get("id") or "").strip()
        if posting_id:
            provider_key = (source, posting_id)
            if provider_key in seen_provider_ids:
                removed_count += 1
                continue
        else:
            provider_key = None

        norm_title = _normalize_text(title)
        norm_company = _normalize_text(posting.get("company"))
        norm_location = _normalize_text(posting.get("location"))

        content_digest: str | None = None
        if norm_title or norm_company or norm_location:
            signature = f"{norm_title}|{norm_company}|{norm_location}"
            content_digest = hashlib.sha256(signature.encode("utf-8")).hexdigest()
            if content_digest in seen_content_hashes:
                removed_count += 1
                continue

        if provider_key is not None:
            seen_provider_ids.add(provider_key)
        if content_digest is not None:
            seen_content_hashes.add(content_digest)
        unique_postings.append(posting)

    return unique_postings, removed_count
