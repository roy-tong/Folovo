from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import store
from .normalize import clean_text, iso, now_utc

CONTENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS content_projects (
  id TEXT PRIMARY KEY,
  title TEXT,
  seed_type TEXT,
  status TEXT,
  platform TEXT,
  audience TEXT,
  created_at TEXT,
  updated_at TEXT,
  data TEXT
);
CREATE TABLE IF NOT EXISTS content_sources (
  project_id TEXT NOT NULL,
  source_id TEXT NOT NULL,
  type TEXT,
  url TEXT,
  title TEXT,
  trust_tier TEXT,
  status TEXT,
  data TEXT,
  PRIMARY KEY (project_id, source_id)
);
CREATE TABLE IF NOT EXISTS content_items (
  project_id TEXT NOT NULL,
  item_id TEXT NOT NULL,
  evidence_id TEXT,
  source_id TEXT,
  title TEXT,
  url TEXT,
  published_at TEXT,
  lang TEXT,
  category TEXT,
  rank_score REAL,
  data TEXT,
  PRIMARY KEY (project_id, item_id)
);
CREATE TABLE IF NOT EXISTS content_facts (
  project_id TEXT NOT NULL,
  fact_id TEXT NOT NULL,
  statement TEXT,
  evidence_ids TEXT,
  status TEXT,
  data TEXT,
  PRIMARY KEY (project_id, fact_id)
);
CREATE TABLE IF NOT EXISTS content_entities (
  project_id TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  name TEXT,
  type TEXT,
  aliases TEXT,
  data TEXT,
  PRIMARY KEY (project_id, entity_id)
);
CREATE TABLE IF NOT EXISTS content_topics (
  project_id TEXT NOT NULL,
  topic_id TEXT NOT NULL,
  title TEXT,
  status TEXT,
  score REAL,
  data TEXT,
  PRIMARY KEY (project_id, topic_id)
);
CREATE TABLE IF NOT EXISTS content_outlines (
  project_id TEXT NOT NULL,
  outline_id TEXT NOT NULL,
  topic_id TEXT,
  status TEXT,
  data TEXT,
  PRIMARY KEY (project_id, outline_id)
);
CREATE TABLE IF NOT EXISTS content_drafts (
  project_id TEXT NOT NULL,
  draft_id TEXT NOT NULL,
  outline_id TEXT,
  platform TEXT,
  status TEXT,
  data TEXT,
  PRIMARY KEY (project_id, draft_id)
);
CREATE TABLE IF NOT EXISTS content_reviews (
  project_id TEXT NOT NULL,
  review_id TEXT NOT NULL,
  draft_id TEXT,
  verdict TEXT,
  data TEXT,
  PRIMARY KEY (project_id, review_id)
);
CREATE TABLE IF NOT EXISTS content_conversations (
  project_id TEXT NOT NULL,
  turn_id TEXT NOT NULL,
  role TEXT,
  content TEXT,
  created_at TEXT,
  PRIMARY KEY (project_id, turn_id)
);
CREATE TABLE IF NOT EXISTS content_questions (
  project_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  status TEXT,
  data TEXT,
  PRIMARY KEY (project_id, question_id)
);
CREATE TABLE IF NOT EXISTS content_answers (
  project_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  value TEXT,
  source TEXT,
  created_at TEXT,
  PRIMARY KEY (project_id, question_id)
);
CREATE TABLE IF NOT EXISTS content_assumptions (
  project_id TEXT NOT NULL,
  assumption_id TEXT NOT NULL,
  text TEXT,
  source TEXT,
  created_at TEXT,
  PRIMARY KEY (project_id, assumption_id)
);
CREATE TABLE IF NOT EXISTS content_platform_variants (
  project_id TEXT NOT NULL,
  draft_id TEXT NOT NULL,
  platform TEXT NOT NULL,
  variant_id TEXT,
  status TEXT,
  data TEXT,
  PRIMARY KEY (project_id, draft_id, platform)
);
CREATE TABLE IF NOT EXISTS content_workflow_events (
  project_id TEXT NOT NULL,
  event_id TEXT NOT NULL,
  event TEXT,
  status TEXT,
  data TEXT,
  created_at TEXT,
  PRIMARY KEY (project_id, event_id)
);
CREATE TABLE IF NOT EXISTS content_receipts (
  project_id TEXT NOT NULL,
  receipt_id TEXT NOT NULL,
  stage TEXT,
  model TEXT,
  tokens INTEGER,
  cost REAL,
  created_at TEXT,
  data TEXT,
  PRIMARY KEY (project_id, receipt_id)
);
"""


def home() -> Path:
    root = os.environ.get("FOLOVO_HOME")
    path = Path(root).expanduser() if root else Path.home() / ".folovo"
    path.mkdir(parents=True, exist_ok=True)
    return path


def projects_root() -> Path:
    path = home() / "projects"
    path.mkdir(parents=True, exist_ok=True)
    return path


def project_dir(project_id: str) -> Path:
    return projects_root() / project_id


def ensure_schema(conn=None) -> None:
    conn = conn or store.connect(None)
    try:
        conn.executescript(CONTENT_SCHEMA)
        conn.commit()
    finally:
        conn.close()


def _slug(value: str, limit: int = 32) -> str:
    text = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", value or "").strip("-")
    return (text[:limit] or "project").lower()


def new_project_id(title: str = "") -> str:
    base = f"prj-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{_slug(title or 'topic', 16)}"
    project_id = base
    while project_dir(project_id).exists():
        project_id = f"{base}-{uuid.uuid4().hex[:4]}"
    return project_id


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def append_jsonl(project_id: str, filename: str, row: Dict[str, Any]) -> None:
    path = project_dir(project_id) / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(project_id: str, filename: str) -> List[Dict[str, Any]]:
    path = project_dir(project_id) / filename
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def write_json(project_id: str, filename: str, data: Any) -> None:
    _write_json(project_dir(project_id) / filename, data)


def read_json(project_id: str, filename: str, default: Any = None) -> Any:
    return _read_json(project_dir(project_id) / filename, default)


def write_jsonl(project_id: str, filename: str, rows: Iterable[Dict[str, Any]]) -> None:
    path = project_dir(project_id) / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def default_constraints(platform: Optional[str] = None) -> Dict[str, Any]:
    length = 3000
    if platform == "xiaohongshu":
        length = 600
    elif platform in ("x", "twitter"):
        length = 1200
    elif platform in ("newsletter", "linkedin"):
        length = 1200
    elif platform == "zhihu":
        length = 2500
    return {
        "length": length,
        "format": "analysis",
        "tone": "",
        "forbidden": [],
        "angle_hint": "",
    }


def create_project(
    input_text: str,
    seed_type: str = "unknown",
    title: Optional[str] = None,
    project_id: Optional[str] = None,
    platform: Optional[str] = None,
    audience: Optional[str] = None,
    length: Optional[int] = None,
    urls: Optional[Iterable[str]] = None,
    notes: Optional[str] = None,
    seed_article: Optional[Dict[str, Any]] = None,
    host_context: Optional[Dict[str, Any]] = None,
    intent: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_schema()
    text = (input_text or "").strip()
    project_title = clean_text(title or text or "未命名内容任务", 120)
    project_id = project_id or new_project_id(project_title)
    data: Dict[str, Any] = {
        "id": project_id,
        "title": project_title,
        "seed_type": seed_type or "unknown",
        "seed": {
            "text": text,
            "urls": list(urls or []),
            "entities": [],
            "notes": notes or "",
            "article": seed_article or None,
        },
        "status": "created",
        "language": "zh",
        "audience": audience or "",
        "primary_platform": platform or "",
        "platforms": [platform] if platform else [],
        "intake": {"status": "open", "questions_asked": 0, "assumptions": []},
        "constraints": default_constraints(platform),
        "created_at": iso(now_utc()),
        "updated_at": iso(now_utc()),
    }
    if length:
        data["constraints"]["length"] = int(length)
    # 先定这是什么活：润色/观点/热点/深度文章/报告/BP 的证据下限和默认档位不同。
    from . import routing
    routing.apply(data, intent)
    # 任务绑定它开工时实际用的平台口径版本：知识包升级后旧任务不被无感切换。
    from . import platforms as platforms_mod
    platforms_mod.load_profiles()
    data["knowledge"] = platforms_mod.knowledge_source()
    path = project_dir(project_id)
    path.mkdir(parents=True, exist_ok=True)
    _write_json(path / "project.json", data)
    for filename in ("sources.jsonl", "items.jsonl", "facts.jsonl", "conversation.jsonl"):
        (path / filename).touch()
    _write_json(path / "entities.json", [])
    _write_json(path / "coverage.json", {})
    _write_json(path / "topics.json", [])
    (path / "outlines").mkdir(exist_ok=True)
    (path / "drafts").mkdir(exist_ok=True)
    (path / "reviews").mkdir(exist_ok=True)
    (path / "runs").mkdir(exist_ok=True)
    _write_json(path / "platforms.json", {"selected": data["platforms"], "variants": {}})
    save_project(data)
    record_event(project_id, "project_created", {"seed_type": seed_type})
    if host_context:
        from . import host_context as host_context_mod
        data = host_context_mod.apply_to_project(project_id, host_context)
    return data


def load_project(project_id: str) -> Dict[str, Any]:
    path = project_dir(project_id) / "project.json"
    data = _read_json(path)
    if not isinstance(data, dict):
        raise FileNotFoundError(f"project not found: {project_id}")
    return data


def dependency_error(project: Dict[str, Any], artifact: Dict[str, Any], label: str = "artifact") -> str:
    if not isinstance(artifact, dict) or not artifact:
        return f"{label} 不存在"
    if artifact.get("status") == "invalidated":
        return f"{label} 已因宿主上下文变化而失效；请按 next 重新生成"
    current = int(project.get("host_context_revision") or 0)
    revision = int(artifact.get("host_context_revision") or 0)
    if revision != current:
        return f"{label} host_context_revision={revision} 已失效，当前为 {current}；请重新生成"
    return ""


def require_current_dependency(project: Dict[str, Any], artifact: Dict[str, Any],
                               label: str = "artifact") -> None:
    reason = dependency_error(project, artifact, label)
    if reason:
        raise ValueError(reason)


def approval_error(project: Dict[str, Any], artifact: Dict[str, Any],
                   review: Dict[str, Any], label: str = "草稿") -> str:
    stale = dependency_error(project, artifact, label)
    if stale:
        return stale
    if not review:
        return f"{label} 缺少审查记录；先运行 review，不能跳过质量门"
    stale = dependency_error(project, review, "审查记录")
    if stale:
        return stale
    if review.get("verdict") == "FAIL":
        return f"{label} 质量门未通过，不能导出"
    if artifact.get("status") != "approved":
        return f"{label} 尚未批准；先 approve"
    approval = artifact.get("approved_review") or {}
    current = int(project.get("host_context_revision") or 0)
    if int(approval.get("host_context_revision") or 0) != current:
        return f"{label} 批准上下文版本已失效；请重新 approve"
    review_hash = str(review.get("content_sha256") or "")
    approval_hash = str(approval.get("content_sha256") or "")
    if not review_hash:
        return f"{label} 审查记录缺少内容哈希；请重新 review 和 approve"
    artifact_hash = "sha256:" + hashlib.sha256(
        str(artifact.get("markdown") or "").encode("utf-8")).hexdigest()
    if review_hash != artifact_hash:
        return f"{label} 在审查/批准后被修改，原审查已失效；请重新 review 和 approve"
    if not approval_hash:
        return f"{label} 批准记录缺少内容哈希；请重新 approve"
    if approval_hash != artifact_hash or approval_hash != review_hash:
        return f"{label} 批准内容哈希与当前审查或草稿不匹配；请重新 approve"
    if not approval.get("review_id") or approval.get("review_id") != review.get("id"):
        return f"{label} 批准记录与当前审查不匹配；请重新 approve"
    if not str(approval.get("actor") or "").strip():
        return f"{label} 批准记录缺少具名批准人；请由本人在终端重新 approve"
    if approval.get("review_verdict") not in ("PASS", "PASS_WITH_GAP") \
            and not str(approval.get("exception_reason") or "").strip():
        return f"{label} 例外批准缺少原因；请重新 approve 并记录例外"
    return ""


def require_current_approval(project: Dict[str, Any], artifact: Dict[str, Any],
                             review: Dict[str, Any], label: str = "草稿") -> None:
    reason = approval_error(project, artifact, review, label)
    if reason:
        raise ValueError(reason)


def is_current_dependency(project: Dict[str, Any], artifact: Dict[str, Any]) -> bool:
    return not dependency_error(project, artifact)


def content_task_id(project_id: str) -> str:
    """Stable task identity for one content workflow, distinct from project_id."""
    project = load_project(project_id)
    value = str(project.get("content_task_id") or "")
    if value:
        return value
    value = "ct_" + uuid.uuid4().hex[:24]
    project["content_task_id"] = value
    save_project(project)
    return value


def save_project(project: Dict[str, Any]) -> Dict[str, Any]:
    project["updated_at"] = iso(now_utc())
    _write_json(project_dir(project["id"]) / "project.json", project)
    conn = store.connect(None)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO content_projects "
            "(id, title, seed_type, status, platform, audience, created_at, updated_at, data) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                project["id"],
                project.get("title", ""),
                project.get("seed_type", ""),
                project.get("status", ""),
                project.get("primary_platform", ""),
                project.get("audience", ""),
                project.get("created_at", ""),
                project.get("updated_at", ""),
                json.dumps(project, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return project


def list_projects() -> List[Dict[str, Any]]:
    projects = []
    for path in sorted(projects_root().iterdir()):
        if path.is_dir() and (path / "project.json").exists():
            data = _read_json(path / "project.json")
            if isinstance(data, dict):
                projects.append(data)
    return sorted(projects, key=lambda item: item.get("updated_at", ""), reverse=True)


def set_status(project: Dict[str, Any], status: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    project["status"] = status
    save_project(project)
    record_event(project["id"], "status_changed", {"status": status, **(payload or {})})
    return project


def record_event(project_id: str, event: str, payload: Optional[Dict[str, Any]] = None) -> None:
    event_id = f"evt-{uuid.uuid4().hex[:12]}"
    created = iso(now_utc()) or ""
    data = payload or {}
    append_jsonl(project_id, "conversation.jsonl", {"type": "event", "event": event, "created_at": created, **data})
    conn = store.connect(None)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO content_workflow_events "
            "(project_id, event_id, event, status, data, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (project_id, event_id, event, data.get("status", ""), json.dumps(data, ensure_ascii=False), created),
        )
        conn.commit()
    finally:
        conn.close()


def add_assumption(project: Dict[str, Any], text: str, source: str = "default") -> bool:
    text = clean_text(text, 240)
    if not text:
        return False
    assumptions = project.setdefault("intake", {}).setdefault("assumptions", [])
    if text in assumptions:
        return False
    assumptions.append(text)
    save_project(project)
    conn = store.connect(None)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO content_assumptions "
            "(project_id, assumption_id, text, source, created_at) VALUES (?, ?, ?, ?, ?)",
            (project["id"], f"as-{uuid.uuid4().hex[:10]}", text, source, iso(now_utc())),
        )
        conn.commit()
    finally:
        conn.close()
    return True


def item_key(item: Dict[str, Any]) -> str:
    basis = item.get("url") or item.get("url_page") or item.get("id") or item.get("title")
    return hashlib.sha1(str(basis).encode("utf-8")).hexdigest()[:16]
