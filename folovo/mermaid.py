"""Mermaid rendering contract.

Mermaid itself is a JavaScript renderer; the core stays standard-library-only.
A host that wants `` ```mermaid `` blocks rendered must provide an external
command that reads Mermaid source from stdin and writes one SVG document to
stdout. Configure it with ``FOLOVO_MERMAID_RENDERER`` (for example a wrapper
around ``mmdc``). A missing or failing renderer is an explicit error — the
product never fakes a diagram.
"""
from __future__ import annotations

import os
import shlex
import subprocess


def render_mermaid(source: str, renderer: str = "") -> str:
    """Render Mermaid source to SVG through the configured external command."""
    command = str(renderer or os.environ.get("FOLOVO_MERMAID_RENDERER", "")).strip()
    if not command:
        raise ValueError(
            "Mermaid 渲染器未配置：设置 FOLOVO_MERMAID_RENDERER（stdin 输入 Mermaid 源码，"
            "stdout 输出 SVG），或改用 ```svg 块提交已渲染的 SVG"
        )
    try:
        args = shlex.split(command)
    except ValueError as exc:
        raise ValueError("Mermaid 渲染器命令无效：%s" % exc) from exc
    if not args:
        raise ValueError("Mermaid 渲染器命令为空")
    try:
        completed = subprocess.run(
            args,
            input=str(source or ""),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Mermaid 渲染器执行失败：%s" % exc) from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[:300]
        raise ValueError("Mermaid 渲染器返回 %s：%s" % (completed.returncode, detail or "无输出"))
    svg = (completed.stdout or "").strip()
    if "<svg" not in svg.lower():
        raise ValueError("Mermaid 渲染器没有输出 SVG")
    return svg
