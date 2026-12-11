"""Folovo 每次「用上了还是没接上」共享能力的运行记录。

为什么需要
----------
Folovo 的一批能力是可选的：共享平台知识包、My Taste Creative Direction、
演示稿渲染器、族级公共策略。缺任何一样都不该让内容生产失败，所以它们各自
回退到本地实现——回退是对的，但以前只写在一次命令的输出里：跑完就没了，
没人能回答「这个月有多少次其实没接上共享层」。

这里把每次真实的选择记进 ``$FOLOVO_HOME/capabilities.jsonl``，格式用族级
``ovo.capability-usage/1``（``ovo_acceptance/capability_usage.py``）。这样
Folovo 是那个共享模块的真实消费者，而不是让它停在「写好了没人用」。

纪律
----
- 记录是运维遥测，**不是业务结果**：一次 ``ok`` 只说明这条路径接上了共享层，
  不说明内容更好，更不说明可发布。
- 回退记 ``fallback`` 并写明回落原因，失败记 ``failed``，不折进 ``ok`` 充数。
- 共享层本身不可用时，这里返回 ``recorded: False`` 并说明原因；不静默假装
  记过了，也不因为记不了就把主流程变成失败。
- 同一进程内同样的状态只记一次（``once_key``）：一次运行里反复取知识包不应
  刷出一堆同样的行。
"""
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

SCHEMA = "ovo.capability-usage/1"
PRODUCT = "folovo"
BOUNDARY = "使用记录不是业务结果；回退与失败分开记，不折进 ok"

# 文件上限：到顶后只保留最近的一半，避免遥测把磁盘吃掉。
MAX_RECORDS = 2000
KEEP_RECORDS = 1000

_module: Optional[Any] = None
_resolved = False
_seen: set = set()


def _candidate_roots() -> list:
    roots = []
    env = os.environ.get("OVO_LAB_HOME") or os.environ.get("OVO_ACCEPTANCE_HOME")
    if env:
        roots.append(Path(env).expanduser())
    for parent in Path(__file__).resolve().parents:
        # 族级仓库改名前的目录名也要认：`临时工作区/<agent>/` 里还有改名前建的
        # 整套 checkout，旧 checkout 里的 Folovo 仍要能取到验收层。
        for name in ("ovo-lab", "ovo-acceptance"):
            candidate = parent / name
            if (candidate / "ovo_acceptance" / "capability_usage.py").is_file():
                roots.append(candidate)
    return roots


def _load():
    """Import ``ovo_acceptance.capability_usage`` from anywhere we can find it."""
    global _module, _resolved
    if _resolved:
        return _module
    _resolved = True
    try:
        _module = importlib.import_module("ovo_acceptance.capability_usage")
        return _module
    except ImportError:
        pass
    for root in _candidate_roots():
        text = str(root)
        added = text not in sys.path
        if added:
            sys.path.insert(0, text)
        try:
            _module = importlib.import_module("ovo_acceptance.capability_usage")
            return _module
        except ImportError:
            if added and text in sys.path:
                sys.path.remove(text)
    return None


def reset() -> None:
    """测试与长驻宿主用：清掉导入缓存和去重键。"""
    global _module, _resolved
    _module = None
    _resolved = False
    _seen.clear()


def enabled() -> bool:
    return _load() is not None


def log_path() -> Path:
    from . import projects

    return projects.home() / "capabilities.jsonl"


def _trim(path: Path) -> None:
    """文件到顶后保留最近 KEEP_RECORDS 行；读坏了就不动它。"""
    try:
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError:
        return
    if len(lines) <= MAX_RECORDS:
        return
    try:
        path.write_text("\n".join(lines[-KEEP_RECORDS:]) + "\n", encoding="utf-8")
    except OSError:
        return


def record(capability: str, *, status: str = "ok", fallback: str = "",
           detail: str = "", host: str = "", duration_ms=None,
           once_key: str = "") -> Dict[str, Any]:
    """记一条能力使用；共享层不可用或已记过时返回原因，不抛错。"""
    key = str(once_key or "")
    if key:
        if key in _seen:
            return {"recorded": False, "reason": "duplicate_in_process", "once_key": key}
        _seen.add(key)
    module = _load()
    try:
        from . import telemetry as ovo_telemetry
        ovo_telemetry.emit(
            {"ok": "capability.completed", "failed": "capability.failed",
             "fallback": "capability.fallback"}.get(status, "capability.completed"),
            status={"ok": "completed", "failed": "failed",
                    "fallback": "fallback"}.get(status, "unknown"),
            duration_ms=duration_ms,
            fallback_code=fallback or None,
            product_status=status,
            product_event="capability.shared_layer",
            details={"phase": "shared_layer", "stage_id": "capability",
                     "reason_code": fallback or capability})
    except Exception:
        pass
    if module is None:
        return {"recorded": False, "reason": "ovo_acceptance not importable",
                "capability": capability, "status": status}
    path = log_path()
    try:
        row = module.record(path, capability=capability, product=PRODUCT, host=host,
                            status=status, duration_ms=duration_ms,
                            fallback=fallback, detail=detail)
    except (OSError, ValueError) as exc:  # 记不了日志不能把主流程变成失败
        return {"recorded": False, "reason": "record failed: %s" % exc,
                "capability": capability, "status": status}
    _trim(path)
    return {"recorded": True, "schema": SCHEMA, "path": str(path), "row": row}


def report(limit: int = 5) -> Dict[str, Any]:
    """这次运行时能力接线的汇总：谁接上了、谁回退了、回退了为什么。"""
    module = _load()
    path = log_path()
    body: Dict[str, Any] = {
        "schema": "folovo.capability-report/1",
        "enabled": module is not None,
        "path": str(path),
        "boundary": BOUNDARY,
    }
    if module is None:
        body["reason"] = "ovo_acceptance 不可导入，Folovo 只按本地实现运行，也没有记录"
        return body
    try:
        from ovo_acceptance import runtime_manifest  # type: ignore
        body["module"] = runtime_manifest.module_record(module, distribution="ovo-lab")
    except (ImportError, OSError, TypeError, ValueError):
        pass
    summary = module.summarize(path)
    body["summary"] = summary
    # 最近的回落原因：比计数更能说明「到底哪里没接上」。
    recent = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and (row.get("fallback") or row.get("status") == "failed"):
                recent.append({"at": row.get("at"), "capability": row.get("capability"),
                               "status": row.get("status"), "fallback": row.get("fallback"),
                               "detail": row.get("detail")})
    body["recent_problems"] = recent[-max(1, int(limit)):]
    return body
