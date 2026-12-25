from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

PLATFORM_PROFILES: Dict[str, Dict[str, Any]] = {
    "wechat": {
        "id": "wechat", "name": "公众号",
        "min": 1500, "max": 4000, "default": 3000, "title_max": 30,
        "tone": "口语简洁、有判断、零冗余",
        "structure": ["hook", "sections", "closing"],
        "requires": ["inline_citations", "section_headings", "closing_question"],
        "forbids": ["标题党", "未证实指控", "陌生内部代号", "问A答B假因果", "冗长修饰语", "封面堆砌无关杂字"],
    },
    "xiaohongshu": {
        "id": "xiaohongshu", "name": "小红书",
        "min": 300, "max": 900, "default": 600, "title_max": 20, "paragraph_max": 180,
        "tone": "口语、具体、有情绪",
        "structure": ["hook", "short_paragraphs", "tags"],
        "requires": ["tags", "short_paragraphs"],
        "forbids": ["长段落", "学术腔"],
    },
    "zhihu": {
        "id": "zhihu", "name": "知乎",
        "min": 1500, "max": 4500, "default": 2500, "title_max": 50,
        "tone": "理性、有证据、正面回答",
        "structure": ["question_title", "argument", "counterpoint", "conclusion"],
        "requires": ["inline_citations", "counterpoint"],
        "forbids": ["无来源的绝对化"],
    },
    "x": {
        "id": "x", "name": "X / Twitter",
        "min": 300, "max": 2500, "default": 1200, "title_max": 80, "paragraph_max": 280,
        "tone": "短、锋利、可转发",
        "structure": ["thread"],
        "requires": ["thread"],
        "forbids": ["长段落"],
    },
    "blog": {
        "id": "blog", "name": "博客/官网",
        "min": 2000, "max": 6000, "default": 3000, "title_max": 60,
        "tone": "专业、完整",
        "structure": ["seo_title", "h2_h3", "faq"],
        "requires": ["section_headings", "inline_citations"],
        "forbids": [],
    },
    "newsletter": {
        "id": "newsletter", "name": "Newsletter",
        "min": 800, "max": 1800, "default": 1200, "title_max": 60,
        "tone": "轻、信息密度高",
        "structure": ["summary", "items", "links"],
        "requires": ["summary", "links"],
        "forbids": ["长段落"],
    },
    "linkedin": {
        "id": "linkedin", "name": "LinkedIn",
        "min": 800, "max": 1800, "default": 1200, "title_max": 80,
        "tone": "专业、克制",
        "structure": ["hook", "takeaways", "question"],
        "requires": ["short_paragraphs"],
        "forbids": ["过度营销"],
    },
    "video": {
        "id": "video", "name": "视频脚本",
        "min": 800, "max": 3000, "default": 1200, "title_max": 60,
        "tone": "口语、画面感",
        "structure": ["hook", "chapters", "b_roll", "closing"],
        "requires": ["timecodes"],
        "forbids": ["纯文字稿无画面提示"],
    },
}


def load_profiles(intent: str = "editorial_insight") -> Dict[str, Dict[str, Any]]:
    """平台口径：本地常量 → 项目内 config 覆盖 → 共享知识包覆盖。

    共享知识包可用时以它为口径正本（`ovo_content`，按编辑型意图
    `editorial_insight` 取规则），不可用时退回本地常量，并在
    `knowledge_source()` 里如实报告回落，不静默切换。
    """
    profiles = {key: dict(value) for key, value in PLATFORM_PROFILES.items()}
    config_dir = Path(__file__).resolve().parent.parent / "config" / "platforms"
    if config_dir.exists():
        for path in sorted(config_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(data, dict) and data.get("id"):
                key = str(data["id"])
                profiles.setdefault(key, {}).update(data)
    from . import knowledge
    knowledge.overlay(profiles, intent=intent)
    return profiles


def knowledge_source() -> Dict[str, Any]:
    """最近一次解析用的知识来源：shared / local，含 pack 版本与摘要。"""
    from . import knowledge
    return knowledge.last_report()


def platform_ids() -> List[str]:
    return list(load_profiles().keys())


def title_of(markdown: str) -> str:
    for line in markdown.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def _strip_citations(markdown: str) -> str:
    return re.sub(r"\s*\[E\d+\]", "", markdown)


def _citation_list(markdown: str, evidence_map: Dict[str, Dict[str, Any]]) -> str:
    ids = sorted(set(re.findall(r"\[(E\d+)\]", markdown)), key=lambda x: int(x[1:]))
    if not ids:
        return ""
    lines = ["", "参考来源："]
    for eid in ids:
        row = evidence_map.get(eid) or {}
        title = row.get("title") or row.get("statement") or eid
        url = row.get("url") or ""
        lines.append(f"- {eid} {title}" + (f"：{url}" if url else ""))
    return "\n".join(lines)


def _sections(markdown: str) -> List[str]:
    parts = re.split(r"\n(?=## )", markdown)
    return [part.strip() for part in parts if part.strip()]


def adapt_fallback(
    markdown: str,
    platform: str,
    evidence_map: Optional[Dict[str, Dict[str, Any]]] = None,
    tags: Optional[List[str]] = None,
) -> str:
    profiles = load_profiles()
    profile = profiles.get(platform) or profiles["wechat"]
    evidence_map = evidence_map or {}
    title = title_of(markdown) or "未命名"
    body = markdown
    if platform == "xiaohongshu":
        sections = _sections(markdown)
        body_text = "\n\n".join(_strip_citations(sections[i]) for i in range(min(3, len(sections))))
        paragraphs = []
        for para in body_text.split("\n\n"):
            sentences = re.split(r"(?<=[。！？!?])", para.strip())
            chunk = ""
            for sentence in sentences:
                if chunk and len(chunk) + len(sentence) > 110:
                    paragraphs.append(chunk.strip())
                    chunk = sentence
                else:
                    chunk += sentence
            if chunk.strip():
                paragraphs.append(chunk.strip())
        body_text = "\n\n".join(paragraphs)
        body_text = re.sub(r"\n{3,}", "\n\n", body_text).strip()
        # 平台长度取 profile 的 max（小红书 900），不再写死 700；
        # 700 只是产品推广口径，编辑型内容按 900 执行。
        max_len = int(profile.get("max") or 700)
        if len(body_text) > max_len:
            body_text = body_text[: max(0, max_len - 10)].rstrip() + "…"
        tag_line = " ".join(f"#{tag}" for tag in (tags or ["AI", "科技", "产品"])[:6] if tag)
        body = f"# {title}\n\n{body_text}\n\n{tag_line}\n"
    elif platform == "x":
        chunks: List[str] = []
        for para in re.split(r"\n{2,}", _strip_citations(markdown)):
            para = re.sub(r"^#+\s*", "", para).strip()
            if not para:
                continue
            while len(para) > 280:
                cut = para.rfind("。", 0, 280)
                if cut < 80:
                    cut = 280
                chunks.append(para[: cut + 1].strip())
                para = para[cut + 1 :].strip()
            if para:
                chunks.append(para)
        body = "\n\n---\n\n".join(chunks[:12])
        if len(chunks) > 12:
            body += "\n\n---\n\n（完整论证见原文）"
    elif platform == "video":
        parts = _sections(markdown)
        lines = [f"# {title}", ""]
        for index, part in enumerate(parts):
            minutes = index * 1
            heading = re.sub(r"^##\s*", "", part.splitlines()[0])
            lines.append(f"## [00:{minutes:02d}] {heading}")
            lines.extend(part.splitlines()[1:])
            lines.append("")
            lines.append("【画面提示】配合本节关键数字/产品截图。")
            lines.append("")
        body = "\n".join(lines)
    elif platform == "newsletter":
        body = markdown
    elif platform == "blog":
        body = markdown
        if "> " not in body[:200]:
            body = f"> {profile.get('tone', '')}｜Folovo 生成\n\n" + body
    elif platform == "linkedin":
        sections = _sections(markdown)
        body_text = _strip_citations("\n\n".join(sections[:4]))[:1400]
        body = f"# {title}\n\n{body_text}\n\n你怎么看？\n" + _citation_list(markdown, evidence_map)
    else:
        body = markdown
    return body.strip() + "\n"


_OFFICIAL_GATE_PATTERNS = {
    "contact_info": re.compile(r"(?:加微|加我微信|vx[:：\s]*[a-z0-9_-]{4,}|微信号[:：\s]*[a-z0-9_-]{4,})", re.I),
    "induce_follow": re.compile(r"(?:关注后回复|四连拿|点赞自取|关注领取)"),
    "induce_share": re.compile(r"(?:转发抽奖|分享解锁|集赞免费)"),
    "anxiety_sell": re.compile(r"(?:再不.{0,8}就晚了|不学就会被淘汰)"),
}


def fit(markdown: str, platform: str, intent: str = "") -> Dict[str, Any]:
    profiles = load_profiles()
    profile = profiles.get(platform) or profiles["wechat"]
    chars = len(re.sub(r"\s", "", markdown))
    title = title_of(markdown)
    citations = len(re.findall(r"\[E\d+\]", markdown))
    paragraphs = [p for p in re.split(r"\n{2,}", markdown) if p.strip() and not p.startswith("#")]
    max_para = max((len(re.sub(r"\s", "", p)) for p in paragraphs), default=0)
    tags = len(re.findall(r"#[^\s#]+", markdown))
    thread_parts = len([p for p in re.split(r"\n---\n", markdown) if p.strip()])
    issues: List[str] = []
    warnings: List[str] = []
    if intent != "polish" and chars < int(profile["min"] * 0.7):
        issues.append(f"长度 {chars} 低于 {profile['name']} 下限 {profile['min']}")
    if chars > int(profile["max"]):
        issues.append(f"长度 {chars} 超过 {profile['name']} 上限 {profile['max']}")
    if profile.get("title_max") and len(title) > int(profile["title_max"]):
        warnings.append(f"标题 {len(title)} 字，超过 {profile['name']} 建议 {profile['title_max']}")
    if platform == "xiaohongshu" and tags < 3:
        issues.append("小红书缺少标签（至少 3 个）")
    paragraph_max = int(profile.get("paragraph_max") or 0)
    if paragraph_max and max_para > paragraph_max:
        issues.append(f"最长段落 {max_para} 字，超过 {profile['name']} 上限 {paragraph_max}")
    if platform == "x" and thread_parts < 3:
        warnings.append(f"thread 只有 {thread_parts} 段，建议 5–12 段")
    if intent != "polish" and platform in ("wechat", "zhihu", "blog") and citations == 0:
        issues.append(f"{profile['name']} 缺少行内引用")
    for gate in profile.get("official_gates") or []:
        det = str(gate.get("detector") or gate.get("code") or "")
        pat = _OFFICIAL_GATE_PATTERNS.get(det)
        if pat and pat.search(markdown):
            msg = f"官方合规提醒[{gate.get('code')}]: {gate.get('fix') or gate.get('statement') or det}"
            if msg not in warnings:
                warnings.append(msg)
    verdict = "FAIL" if issues else ("PASS_WITH_GAP" if warnings else "PASS")
    return {
        "platform": platform,
        "profile": profile["name"],
        "chars": chars,
        "title_chars": len(title),
        "citations": citations,
        "max_paragraph": max_para,
        "tags": tags,
        "thread_parts": thread_parts,
        "issues": issues,
        "warnings": warnings,
        "verdict": verdict,
    }
