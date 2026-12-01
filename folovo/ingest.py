from __future__ import annotations

import hashlib
import re
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from .http import fetch
from .normalize import canonical_url, clean_text, iso, now_utc, parse_datetime

EVENT_WORDS = (
    "发布", "发布会", "事故", "翻车", "收购", "并购", "融资", "政策", "法案",
    "大会", "比赛", "判决", "召回", "爆炸", "裁员", "离职", "上任", "辞职",
    "抗议", "调查", "处罚", "禁令", "合作", "签约", "断供", "涨价", "降价",
)
PRODUCT_WORDS = ("产品", "型号", "功能", "定价", "售价", "上线", "开售", "版本", "硬件", "设备")
COMPANY_WORDS = ("公司", "集团", "科技", "创始人", "CEO", "融资", "估值", "上市", "财报", "员工")
NOISE_MARKERS = (
    "cf_app_waf", "cf-browser-verification", "just a moment", "access denied",
    "enable javascript", "attention required", "captcha", "安全验证", "访问被拒绝",
)
STOP_ENTITIES = {
    "AI", "API", "CEO", "CTO", "GPU", "CPU", "LLM", "SaaS", "App", "APP",
    "今天", "昨天", "明天", "我们", "你们", "他们", "这个", "那个",
}


def detect_seed_type(text: str, urls: Optional[List[str]] = None, explicit: str = "auto") -> str:
    explicit = (explicit or "auto").strip().lower()
    if explicit not in ("", "auto", "unknown"):
        return explicit
    raw = (text or "").strip()
    urls = urls or []
    if urls:
        return "article" if len(urls) == 1 else "mixed"
    if re.match(r"^https?://", raw, re.I):
        return "article"
    if raw.lower().endswith((".pdf", ".md", ".txt")) and Path(raw).expanduser().exists():
        return "article"
    if not raw:
        return "unknown"
    if any(word in raw for word in EVENT_WORDS) and len(raw) <= 240:
        return "event"
    if any(word in raw for word in PRODUCT_WORDS) and len(raw) <= 120:
        return "product"
    if any(word in raw for word in COMPANY_WORDS) and len(raw) <= 80:
        return "company"
    if len(raw) > 300 or "\n" in raw:
        return "text"
    return "unknown"


def seed_title(text: str, url: Optional[str] = None) -> str:
    raw = (text or "").strip()
    if raw:
        first = re.split(r"[\n。！？!?，,]", raw, 1)[0].strip()
        first = re.sub(r"^(我想写|想写|帮我|关于|一篇|写一篇|分析|最近|我觉得|感觉)", "", first).strip()
        first = re.sub(r"(很热|很火|最近|值得写|可以写|怎么办|如何写|吧|呢)+$", "", first).strip()
        if first:
            return clean_text(first, 80)
    if url:
        parts = [part for part in urlsplit(url).path.split("/") if part]
        if parts:
            return clean_text(parts[-1].replace("-", " "), 80)
    return "未命名内容任务"


def _meta(soup: Any, names: List[str]) -> str:
    for name in names:
        tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        if tag and tag.get("content"):
            return clean_text(tag["content"], 500)
    return ""


def _extract_html_with_bs4(html: str, url: str) -> Dict[str, Any]:
    from bs4 import BeautifulSoup  # type: ignore

    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg"]):
        tag.decompose()
    title = _meta(soup, ["og:title", "twitter:title"]) or clean_text(soup.title.get_text(" ", strip=True) if soup.title else "", 200)
    if not title:
        h1 = soup.find("h1")
        title = clean_text(h1.get_text(" ", strip=True), 200) if h1 else ""
    description = _meta(soup, ["og:description", "description", "twitter:description"])
    author = _meta(soup, ["author", "article:author", "og:article:author"])
    published = _meta(soup, ["article:published_time", "datePublished", "og:published_time", "pubdate"])
    candidates = []
    for selector in ("article", "main", "[role=main]", ".article-content", ".post-content", ".content"):
        node = soup.select_one(selector)
        if node:
            candidates.append(node)
    candidates.append(soup.body or soup)
    best = max(candidates, key=lambda node: len(node.get_text(" ", strip=True)))
    paragraphs = [clean_text(p.get_text(" ", strip=True), 2000) for p in best.find_all(["p", "h2", "h3", "li"])]
    paragraphs = [p for p in paragraphs if p]
    text = "\n".join(paragraphs) if paragraphs else clean_text(best.get_text(" ", strip=True), 30000)
    return {
        "url": canonical_url(url),
        "title": title or seed_title(text, url),
        "summary": description or text[:300],
        "text": text[:30000],
        "author": author or None,
        "published_at": iso(parse_datetime(published)) if published else None,
    }


class _TextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.title: List[str] = []
        self.meta: Dict[str, str] = {}
        self.skip = 0
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: List[Any]) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "nav", "header", "footer", "aside", "noscript"):
            self.skip += 1
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            values = dict(attrs)
            key = values.get("property") or values.get("name")
            if key and values.get("content"):
                self.meta[key.lower()] = values["content"]

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "nav", "header", "footer", "aside", "noscript") and self.skip:
            self.skip -= 1
        if tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title.append(data)
        elif not self.skip:
            text = data.strip()
            if text:
                self.parts.append(text)


def _extract_html_stdlib(html: str, url: str) -> Dict[str, Any]:
    parser = _TextHTMLParser()
    parser.feed(html)
    text = "\n".join(parser.parts)
    title = clean_text(" ".join(parser.title), 200) or seed_title(text, url)
    description = clean_text(parser.meta.get("og:description") or parser.meta.get("description") or "", 500)
    return {
        "url": canonical_url(url),
        "title": title,
        "summary": description or text[:300],
        "text": text[:30000],
        "author": clean_text(parser.meta.get("author") or "", 120) or None,
        "published_at": iso(parse_datetime(parser.meta.get("article:published_time") or "")) if parser.meta.get("article:published_time") else None,
    }


def _extract_pdf_bytes(data: bytes, url: str = "") -> Dict[str, Any]:
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        raise RuntimeError("PDF 需要可选依赖 pypdf；请先安装 pypdf，或把 PDF 转成文本。")
    reader = PdfReader(BytesIO(data))
    pages = [page.extract_text() or "" for page in reader.pages]
    text = "\n".join(pages).strip()
    return {
        "url": canonical_url(url),
        "title": seed_title(text, url),
        "summary": text[:300],
        "text": text[:50000],
        "author": None,
        "published_at": None,
    }


def fetch_article(url: str, timeout: int = 20) -> Dict[str, Any]:
    resp = fetch(url, timeout=timeout)
    if resp.status != 200:
        raise RuntimeError(f"抓取失败：{resp.error or resp.status}")
    content_type = resp.headers.get("content-type", "").lower()
    if "pdf" in content_type or url.lower().endswith(".pdf"):
        article = _extract_pdf_bytes(resp.body, url)
    else:
        html = resp.text()
        from . import knowledge
        shared = knowledge.shared_documents()
        if shared is not None and not callable(getattr(shared, "parse_web", None)):
            shared = None
        if shared is not None:
            parsed = shared.parse_web(html, source=url)
            article = {
                "url": canonical_url(url), "title": parsed.get("title") or seed_title(parsed["text"], url),
                "summary": parsed["text"][:300], "text": parsed["text"][:30000],
                "author": None, "published_at": None,
                "extract_backend": parsed.get("backend") or "shared",
            }
        else:
            try:
                article = _extract_html_with_bs4(html, url)
                article["extract_backend"] = "bs4"
            except Exception:
                article = _extract_html_stdlib(html, url)
                article["extract_backend"] = "stdlib"
    blob = ((article.get("title") or "") + " " + (article.get("text") or "")).lower()
    if any(marker in blob for marker in NOISE_MARKERS):
        raise RuntimeError("页面被反爬/WAF 拦截，未作为证据入库")
    article["url"] = canonical_url(url)
    article["content_hash"] = "sha1:" + hashlib.sha1((article.get("text") or "").encode("utf-8")).hexdigest()
    article["fetched_at"] = iso(now_utc())
    return article


def read_file(path: str) -> Dict[str, Any]:
    file_path = Path(path).expanduser()
    if not file_path.exists():
        raise FileNotFoundError(path)
    suffix = file_path.suffix.lower()
    from . import knowledge
    shared = knowledge.shared_documents()
    if shared is not None and suffix in (".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx"):
        parsed = shared.parse(file_path)
        text = str(parsed.get("text") or "")
        return {
            "url": "", "title": parsed.get("title") or seed_title(text),
            "summary": text[:300], "text": text[:50000], "author": None,
            "published_at": None, "content_hash": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "parse_backend": parsed.get("backend") or "shared",
            "document_metadata": parsed.get("metadata") or {},
        }
    if suffix == ".pdf":
        return _extract_pdf_bytes(file_path.read_bytes(), str(file_path))
    if suffix == ".docx":
        try:
            import docx  # type: ignore
        except ImportError:
            raise RuntimeError("DOCX 需要可选依赖 python-docx；请先安装，或把 DOCX 转成文本。")
        doc = docx.Document(str(file_path))
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        return {
            "url": "",
            "title": seed_title(text),
            "summary": text[:300],
            "text": text[:50000],
            "author": None,
            "published_at": None,
            "content_hash": "sha1:" + hashlib.sha1(text.encode("utf-8")).hexdigest(),
        }
    text = file_path.read_text(encoding="utf-8", errors="replace")
    return {
        "url": "",
        "title": seed_title(text),
        "summary": text[:300],
        "text": text[:50000],
        "author": None,
        "published_at": None,
        "content_hash": "sha1:" + hashlib.sha1(text.encode("utf-8")).hexdigest(),
    }


def seed_entities(text: str, limit: int = 8) -> List[str]:
    raw = text or ""
    entities: List[str] = []
    patterns = [
        r"“([^”]{2,30})”",
        r"\"([^\"]{2,30})\"",
        r"([A-Z][A-Za-z0-9.+-]{1,30})",
        r"([\u4e00-\u9fffA-Za-z0-9]{2,24}(?:公司|集团|科技|实验室|研究院|大学|银行|汽车|机器人|智能|平台))",
    ]
    for pattern in patterns:
        for match in re.findall(pattern, raw):
            name = clean_text(match, 40)
            if name and name not in STOP_ENTITIES and name not in entities:
                entities.append(name)
            if len(entities) >= limit:
                return entities
    return entities


def _text_query(text: str) -> str:
    raw = clean_text(text, 120)
    clauses = [part.strip() for part in re.split(r"[，。！？；,;!?]|(?<!\d)\.|\.(?!\d)", raw) if part.strip()]
    candidates = []
    for clause in clauses:
        clause = re.sub(r"^(我想写|想写|帮我|关于|一篇|写一篇|分析|最近|我觉得|感觉)", "", clause).strip()
        clause = re.sub(r"(很热|很火|最近|值得写|可以写|怎么办|如何写|吧|呢)$", "", clause).strip()
        clause = clause.replace("最近", "").strip()
        # 「AI 编程 Agent 从代码补全走向接管任务」只保留主语，避免整句进检索
        subject = re.match(r"^(.{2,24}?)(?:从|由).+?(?:走向|转向|变成)", clause)
        if subject:
            clause = subject.group(1).strip()
        clause = re.sub(r"(开始|正在|已经|即将)", "", clause).strip()
        clause = re.sub(r"(会怎么变|怎么办|如何|为什么|是不是|是否)$", "", clause).strip()
        clause = re.sub(r"(发布|上线|推出|开售|亮相|官宣)$", "", clause).strip()
        if 2 <= len(clause) <= 20:
            candidates.append(clause)
    try:
        import jieba.analyse  # type: ignore

        jieba_tags = [tag for tag in jieba.analyse.extract_tags(raw, topK=4) if 2 <= len(tag) <= 20]
    except Exception:
        jieba_tags = []
    stop = {"一篇分析", "分析", "文章", "内容", "分享", "观点", "写一篇", "想法", "行业分析", "市场分析", "产品分析"}
    candidates = [item for item in candidates if item not in stop and "一篇" not in item]
    if not candidates:
        candidates = jieba_tags or [raw[:16]]
    base = candidates[0]
    # 常见复合词拆出一个更短的查询变体，例如「AI 眼镜市场」→「AI 眼镜」
    for suffix in ("市场", "行业", "赛道", "产品", "公司"):
        if base.endswith(suffix) and len(base) > len(suffix) + 2:
            base = base[: -len(suffix)].strip()
    if len(base) > 16 and jieba_tags:
        base = " ".join(jieba_tags[:2])[:24]
    return base


def seed_queries(text: str, seed_type: str, entities: List[str], limit: int = 5) -> List[str]:
    raw = clean_text(text, 80)
    base = _text_query(text) if text else ""
    if not base:
        base = clean_text(entities[0] if entities else raw, 24)
    if seed_type == "product":
        queries = [base, f"{base} 发布", f"{base} 评测", f"{base} 价格", f"{base} 竞品"]
    elif seed_type == "company":
        queries = [base, f"{base} 融资", f"{base} 产品", f"{base} 财报", f"{base} 争议"]
    elif seed_type == "event":
        queries = [base, f"{base} 回应", f"{base} 时间线", f"{base} 影响", f"{base} 背景"]
    elif seed_type == "article":
        queries = [base, f"{base} 相关", f"{base} 分析", f"{base} 影响"]
    else:
        queries = [base, f"{base} 最新", f"{base} 分析", f"{base} 数据", f"{base} 争议"]
    result: List[str] = []
    for query in queries:
        query = clean_text(query, 40).strip(" ，。！？；:：")
        if 2 <= len(query) <= 24 and query not in result:
            result.append(query)
    return result[:limit]
