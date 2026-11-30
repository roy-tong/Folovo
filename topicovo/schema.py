from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from . import SCHEMA_VERSION


@dataclass
class Source:
    id: str
    name: str
    kind: str
    lang: str = "mixed"
    weight: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Item:
    id: str
    source: Dict[str, Any]
    title: str
    summary: str
    url: str
    published_at: Optional[str]
    fetched_at: str
    lang: str
    category: str
    title_original: Optional[str] = None
    url_page: Optional[str] = None
    author: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    native: Dict[str, Any] = field(default_factory=dict)
    query: Dict[str, Any] = field(default_factory=dict)
    rank_score: float = 0.0
    cluster_id: str = ""
    duplicate_of: Optional[str] = None
    also_seen_in: List[str] = field(default_factory=list)
    duplicate_count: int = 1
    published_at_estimated: bool = False

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["schema_version"] = SCHEMA_VERSION
        return data


def make_source(
    source_id: str,
    name: str,
    kind: str,
    lang: str = "mixed",
    weight: float = 1.0,
) -> Dict[str, Any]:
    return Source(id=source_id, name=name, kind=kind, lang=lang, weight=weight).to_dict()
