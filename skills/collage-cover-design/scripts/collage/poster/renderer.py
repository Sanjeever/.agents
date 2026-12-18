"""Deterministic editorial poster renderer (T1, T2a, T3) for collage-cover-design.

Combines native multi-ratio collages (`xhs_3x4`, `wechat_2.35x1`, `square_1x1`) with
SIL OFL 1.1 open-source fonts (`fonts.py`), measurable backdrop/contrast checks
(`color_guard.py`), and locked HTML/SVG typography rendered via local Headless Chrome.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import html as html_lib
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
from typing import Any

from PIL import Image

from . import color_guard, fonts

FORMATS: dict[str, tuple[str, int, int]] = {
    "xhs_3x4": ("xhs_3x4", 900, 1200),          # @2x -> 1800x2400
    "wechat_235x1": ("wechat_2.35x1", 1175, 500),  # @2x -> 2350x1000
    "share_1x1": ("square_1x1", 600, 600),       # @2x -> 1200x1200
}

TEMPLATE_ALIASES: dict[str, str] = {
    "auto": "auto",
    "all": "all",
    "t1": "t1_strip",
    "t1_strip": "t1_strip",
    "t2": "t2a_scrim_clean",
    "t2a": "t2a_scrim_clean",
    "t2a_scrim_clean": "t2a_scrim_clean",
    "t3": "t3_film_yellow",
    "t3_film_yellow": "t3_film_yellow",
}

ALL_TEMPLATES: tuple[str, ...] = ("t1_strip", "t2a_scrim_clean", "t3_film_yellow")

TEMPLATE_LABELS: dict[str, tuple[str, str]] = {
    "t1_strip": ("T1 强对比贴片纸条", "T1 High-Contrast Strips"),
    "t2a_scrim_clean": ("T2a 黑透通栏 + 纯白无框字", "T2a Translucent Band + White Sans"),
    "t3_film_yellow": ("T3 老电影琥珀黄字（无底框）", "T3 35mm Amber Film Title"),
}

TORN_RIGHT_STRIP_SVG = """
<svg viewBox="0 0 12 110" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg"
     style="position:absolute;top:0;right:-11px;width:12px;height:100%;display:block;pointer-events:none;">
  <path d="M0,0 L7,0 L5,13 L9,26 L6,41 L8,54 L5,68 L9,83 L6,96 L7,110 L0,110 Z"
        fill="{fill}"/>
</svg>
"""

GRAIN_SVG = """
<svg class="paper-grain" style="opacity:{opacity};" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
  <filter id="grainFilter">
    <feTurbulence type="fractalNoise" baseFrequency="0.86" numOctaves="3" stitchTiles="stitch"/>
    <feColorMatrix type="saturate" values="0"/>
  </filter>
  <rect width="100%" height="100%" filter="url(#grainFilter)"/>
</svg>
"""

# 35mm Film Directional Crimson Offset Shadow (crisp top/left edges, tight down-right red shadow)
HALATION_SVG_DEFS = """
<svg width="0" height="0" style="position:absolute;pointer-events:none;" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <filter id="filmOffsetShadow" x="-20%" y="-20%" width="150%" height="160%" color-interpolation-filters="sRGB">
      <feOffset in="SourceAlpha" dx="3.6" dy="4.6" result="off1"/>
      <feGaussianBlur in="off1" stdDeviation="1.7" result="blur1"/>
      <feFlood flood-color="#831B0A" flood-opacity="0.96" result="flood1"/>
      <feComposite in="flood1" in2="blur1" operator="in" result="shadow1"/>

      <feOffset in="SourceAlpha" dx="4.5" dy="5.6" result="off2"/>
      <feGaussianBlur in="off2" stdDeviation="3.4" result="blur2"/>
      <feFlood flood-color="#4F0903" flood-opacity="0.72" result="flood2"/>
      <feComposite in="flood2" in2="blur2" operator="in" result="shadow2"/>

      <feGaussianBlur in="SourceGraphic" stdDeviation="0.2" result="crispText"/>

      <feMerge>
        <feMergeNode in="shadow2"/>
        <feMergeNode in="shadow1"/>
        <feMergeNode in="crispText"/>
      </feMerge>
    </filter>

    <filter id="filmOffsetShadowSub" x="-20%" y="-20%" width="150%" height="160%" color-interpolation-filters="sRGB">
      <feOffset in="SourceAlpha" dx="2.0" dy="2.5" result="off1"/>
      <feGaussianBlur in="off1" stdDeviation="1.1" result="blur1"/>
      <feFlood flood-color="#9A1B0C" flood-opacity="0.95" result="flood1"/>
      <feComposite in="flood1" in2="blur1" operator="in" result="shadow1"/>

      <feOffset in="SourceAlpha" dx="2.5" dy="3.2" result="off2"/>
      <feGaussianBlur in="off2" stdDeviation="2.8" result="blur2"/>
      <feFlood flood-color="#6A0E05" flood-opacity="0.55" result="flood2"/>
      <feComposite in="flood2" in2="blur2" operator="in" result="shadow2"/>

      <feMerge>
        <feMergeNode in="shadow2"/>
        <feMergeNode in="shadow1"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>
</svg>
"""


def find_chrome() -> str:
    """Locate a local Chrome / Chromium / Edge binary for headless HTML/SVG typography rendering."""
    env = os.environ.get("COLLAGE_CHROME_BIN")
    if env and pathlib.Path(env).exists():
        return env
    mac_paths = (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    )
    for p in mac_paths:
        if pathlib.Path(p).exists():
            return p
    for cmd in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "chrome"):
        found = shutil.which(cmd)
        if found:
            return found
    raise RuntimeError(
        "找不到本地 Chrome / Chromium 浏览器，无法渲染带字封面。"
        "请安装 Google Chrome / Chromium，或设置环境变量 COLLAGE_CHROME_BIN。\n"
        "Local Chrome / Chromium binary not found. Install Chrome/Chromium or set COLLAGE_CHROME_BIN."
    )


def visual_len(text: str) -> float:
    """Estimate typographic width in CJK-em units (Latin/digits count as ~0.58em)."""
    total = 0.0
    for ch in text.strip():
        if ord(ch) > 127:
            total += 1.0
        elif ch == " ":
            total += 0.32
        else:
            total += 0.58
    return total


def format_span_html(text: str) -> str:
    """HTML-escape user copy while wrapping Latin/digit tokens in `<span class='en'>`."""
    parts = re.split(r"([A-Za-z0-9][A-Za-z0-9.+&/-]*)", text)
    out: list[str] = []
    for idx, part in enumerate(parts):
        if not part:
            continue
        esc = html_lib.escape(part)
        if idx % 2 == 1:
            out.append(f'<span class="en">{esc}</span>')
        else:
            out.append(esc)
    return "".join(out)


def _split_single_line(raw: str) -> tuple[str, str]:
    """Split a long single headline cleanly without stranding an orphan single CJK char."""
    s = re.sub(r"\s+", " ", raw).strip()
    if visual_len(s) <= 8.5:
        return s, ""
    for sep in ("，", ",", "：", ":", "——", " - ", "、", " "):
        if sep in s:
            best_i = -1
            best_diff = 999.0
            pos = 0
            while True:
                idx = s.find(sep, pos)
                if idx < 0:
                    break
                left = s[:idx].strip()
                right = s[idx + len(sep):].strip()
                if visual_len(left) >= 2.0 and visual_len(right) >= 2.0:
                    diff = abs(visual_len(left) - visual_len(right))
                    if diff < best_diff:
                        best_diff = diff
                        best_i = idx
                pos = idx + len(sep)
            if best_i >= 0:
                return s[:best_i].strip(), s[best_i + len(sep):].strip()
    mid = len(s) // 2
    best = mid
    best_score = 999.0
    for k in range(2, len(s) - 1):
        left, right = s[:k].strip(), s[k:].strip()
        if visual_len(left) < 2.0 or visual_len(right) < 2.0:
            continue
        diff = abs(visual_len(left) - visual_len(right))
        if diff < best_score:
            best_score = diff
            best = k
    return s[:best].strip(), s[best:].strip()


def parse_title(title: str, subtitle: str = "", short_title: str = "") -> dict[str, Any]:
    """Normalize headline lines, optional subtitle, and compact 1:1 share-card label."""
    raw = title.replace("\r\n", "\n").strip()
    if "|" in raw:
        chunks = [c.strip() for c in raw.split("|") if c.strip()]
    elif "\n" in raw:
        chunks = [c.strip() for c in raw.split("\n") if c.strip()]
    else:
        chunks = [raw]

    if not chunks:
        raise ValueError("主标题不能为空 / Title cannot be empty")
    if len(chunks) == 1:
        l1, l2 = _split_single_line(chunks[0])
    else:
        l1 = chunks[0]
        l2 = " ".join(chunks[1:])

    if short_title.strip():
        sq = short_title.strip()
    else:
        cand = l2 if (l2 and visual_len(l2) <= 7.0) else l1
        cand = cand.rstrip("，。！？、,.!?：:")
        if visual_len(cand) > 6.5:
            acc = ""
            for ch in cand:
                if visual_len(acc + ch) > 6.2:
                    break
                acc += ch
            cand = acc.strip() or cand[:5]
        sq = cand

    return {
        "raw_title": title.strip(),
        "l1": l1,
        "l2": l2,
        "sub": subtitle.strip(),
        "sq": sq,
        "l1_html": format_span_html(l1),
        "l2_html": format_span_html(l2) if l2 else "",
        "sub_html": html_lib.escape(subtitle.strip()) if subtitle.strip() else "",
        "sq_html": format_span_html(sq),
    }


def _fit_size(vlen: float, max_px_span: float, default_sz: int, min_sz: int, step_px: float = 0.96) -> int:
    if vlen <= 0:
        return default_sz
    fitted = int(max_px_span / (vlen * step_px))
    return max(min_sz, min(default_sz, fitted))


def _choose_t1_zone(xhs_path: pathlib.Path, t1_pos: str | None = None) -> tuple[str, tuple[float, float, float, float]]:
    """Pick upper-left or lower-mid-left strip anchor on xhs_3x4 using texture busyness."""
    zones = {
        "upper": (0.04, 0.14, 0.78, 0.36),
        "mid": (0.04, 0.45, 0.78, 0.68),
    }
    if t1_pos in zones:
        return t1_pos, zones[t1_pos]
    with Image.open(xhs_path) as im:
        m_up = color_guard.analyze_region(im, zones["upper"])
        m_mid = color_guard.analyze_region(im, zones["mid"])
    if m_mid["busyness"] + 0.025 < m_up["busyness"]:
        return "mid", zones["mid"]
    return "upper", zones["upper"]


def _build_page_html(body_html: str, extra_css: str, ff_css: str, grain_opacity: float, extra_defs: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
  {ff_css}
  *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 100%;
    height: 100%;
    overflow: hidden;
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
    font-feature-settings: "palt" 1;
  }}
  .canvas {{
    position: relative;
    width: 100vw;
    height: 100vh;
    overflow: hidden;
  }}
  .bg-img {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }}
  .sans-bold {{
    font-family: "NotoSansSCLocal", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    font-weight: 700;
  }}
  .sans-light {{
    font-family: "NotoSansSCLocal", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    font-weight: 300;
  }}
  .film-heavy {{
    font-family: "NotoSansSCLocal", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    font-weight: 900;
  }}
  .film-heavy .en {{
    font-family: "OswaldLocal", "NotoSansSCLocal", "Helvetica Neue", sans-serif;
    font-weight: 700;
    letter-spacing: 0.015em;
  }}
  .sans-bold .en {{
    font-family: "NotoSansSCLocal", "Helvetica Neue", sans-serif;
    font-weight: 800;
    letter-spacing: 0.015em;
  }}
  .sans-light .en {{
    font-family: "NotoSansSCLocal", "Helvetica Neue", sans-serif;
    font-weight: 300;
    letter-spacing: 0.02em;
  }}
  .paper-grain {{
    position: absolute;
    inset: 0;
    pointer-events: none;
    z-index: 90;
    mix-blend-mode: multiply;
  }}
  {extra_css}
</style>
</head>
<body>
{extra_defs}
<div class="canvas">
  {body_html}
  {GRAIN_SVG.format(opacity=grain_opacity)}
</div>
</body>
</html>"""


def render_template_html(
    copy_info: dict[str, Any],
    tpl: str,
    fmt: str,
    bg_uri: str,
    ff_css: str,
    cg: dict[str, Any],
    t1_zone: str = "upper",
) -> str:
    """Build deterministic self-contained HTML for a single (template, format) render."""
    l1_v = visual_len(copy_info["l1"])
    l2_v = visual_len(copy_info["l2"])
    sq_v = visual_len(copy_info["sq"])
    has_l2 = bool(copy_info["l2"])

    if tpl == "t1_strip":
        bg1, fg1, bg2, fg2 = cg["t1_strip"]["recommended_pair"]
        sq_bg, sq_fg = cg["t1_strip"]["sq_pair"]

        if fmt == "share_1x1":
            sq_sz = _fit_size(sq_v, 495, 76, 46, step_px=1.00)
            css = f"""
            .tag {{
              position: absolute;
              left: 28px;
              bottom: 44px;
              background: {sq_bg};
              color: {sq_fg};
              padding: 18px 28px 16px 24px;
              font-size: {sq_sz}px;
              line-height: 1.08;
              white-space: nowrap;
              z-index: 20;
            }}"""
            body = f'<img class="bg-img" src="{bg_uri}" alt=""><div class="tag sans-bold">{copy_info["sq_html"]}{TORN_RIGHT_STRIP_SVG.format(fill=sq_bg)}</div>'
            return _build_page_html(body, css, ff_css, grain_opacity=0.04)

        if fmt == "xhs_3x4":
            pos = "left: 42px; top: 176px;" if t1_zone == "upper" else "left: 42px; top: 530px;"
            s1_sz = _fit_size(l1_v, 760, 76, 44, step_px=1.02)
            s2_sz = _fit_size(l2_v, 760, 70, 40, step_px=1.02)
            pad1, pad2, gap = "20px 32px 18px 26px", "20px 30px 18px 26px", "16px"
        else:
            pos = "left: 42px; top: 42px;" if t1_zone == "upper" else "left: 42px; top: 196px;"
            s1_sz = _fit_size(l1_v, 1020, 60, 36, step_px=1.02)
            s2_sz = _fit_size(l2_v, 1020, 54, 32, step_px=1.02)
            pad1, pad2, gap = "14px 26px 12px 22px", "14px 26px 12px 22px", "11px"

        css = f"""
        .strips {{
          position: absolute; {pos}
          display: flex; flex-direction: column; align-items: flex-start; gap: {gap}; z-index: 20;
        }}
        .s1, .s2 {{ position: relative; white-space: nowrap; }}
        .s1 {{ background: {bg1}; color: {fg1}; padding: {pad1}; font-size: {s1_sz}px; line-height: 1.1; }}
        .s2 {{ background: {bg2}; color: {fg2}; padding: {pad2}; font-size: {s2_sz}px; line-height: 1.12; }}
        """
        s2_block = f'<div class="s2 sans-bold">{copy_info["l2_html"]}{TORN_RIGHT_STRIP_SVG.format(fill=bg2)}</div>' if has_l2 else ""
        body = f'<img class="bg-img" src="{bg_uri}" alt=""><div class="strips"><div class="s1 sans-bold">{copy_info["l1_html"]}{TORN_RIGHT_STRIP_SVG.format(fill=bg1)}</div>{s2_block}</div>'
        return _build_page_html(body, css, ff_css, grain_opacity=0.04)

    if tpl == "t2a_scrim_clean":
        alpha = cg["t2a_scrim_clean"]["recommended_alpha"]
        if fmt == "share_1x1":
            sq_sz = _fit_size(sq_v, 520, 82, 48, step_px=1.00)
            css = f"""
            .scrim {{
              position: absolute; left: 0; right: 0; top: 50%; transform: translateY(-50%);
              background: rgba(0, 0, 0, {alpha}); padding: 28px 24px 26px 24px; text-align: center; z-index: 20;
            }}
            .l1 {{ color: #FFFFFF; font-size: {sq_sz}px; line-height: 1.15; white-space: nowrap; }}
            """
            body = f'<img class="bg-img" src="{bg_uri}" alt=""><div class="scrim"><div class="l1 sans-bold">{copy_info["sq_html"]}</div></div>'
            return _build_page_html(body, css, ff_css, grain_opacity=0.04)

        if fmt == "xhs_3x4":
            l1_sz = _fit_size(l1_v, 800, 88, 50, step_px=1.00)
            l2_sz = _fit_size(l2_v, 800, 56, 34, step_px=1.00)
            top_v, pad, mt = "52%", "42px 36px 40px 36px", "14px"
        else:
            l1_sz = _fit_size(l1_v, 1060, 72, 42, step_px=1.00)
            l2_sz = _fit_size(l2_v, 1060, 46, 28, step_px=1.00)
            top_v, pad, mt = "50%", "28px 40px 26px 40px", "10px"

        css = f"""
        .scrim {{
          position: absolute; left: 0; right: 0; top: {top_v}; transform: translateY(-50%);
          background: rgba(0, 0, 0, {alpha}); padding: {pad}; text-align: center; z-index: 20;
        }}
        .l1 {{ color: #FFFFFF; font-size: {l1_sz}px; line-height: 1.16; letter-spacing: 0.015em; white-space: nowrap; }}
        .l2 {{ color: #FFFFFF; font-size: {l2_sz}px; line-height: 1.3; margin-top: {mt}; letter-spacing: 0.02em; white-space: nowrap; }}
        """
        l2_block = f'<div class="l2 sans-light">{copy_info["l2_html"]}</div>' if has_l2 else ""
        body = f'<img class="bg-img" src="{bg_uri}" alt=""><div class="scrim"><div class="l1 sans-bold">{copy_info["l1_html"]}</div>{l2_block}</div>'
        return _build_page_html(body, css, ff_css, grain_opacity=0.04)

    if tpl == "t3_film_yellow":
        film_css = """
          .film-grade {
            position: absolute; inset: 0;
            background: radial-gradient(circle at 50% 48%, rgba(28, 18, 8, 0.05) 0%, rgba(12, 8, 3, 0.20) 100%);
            pointer-events: none; z-index: 10;
          }
          .film-line {
            color: #E49B37;
            letter-spacing: -0.045em;
            white-space: nowrap;
            transform: scaleY(0.92) skewX(-3deg);
            transform-origin: left center;
            filter: url(#filmOffsetShadow);
            padding-right: 18px;
            padding-bottom: 12px;
          }
          .film-sub {
            color: #E29A36;
            font-family: "OswaldLocal", "NotoSansSCLocal", "Helvetica Neue", sans-serif;
            font-weight: 700;
            letter-spacing: 0.02em;
            white-space: nowrap;
            transform: scaleY(0.94) skewX(-2deg);
            transform-origin: left center;
            filter: url(#filmOffsetShadowSub);
            padding-right: 12px;
            padding-bottom: 8px;
          }
        """
        if fmt == "share_1x1":
            sq_sz = _fit_size(sq_v, 520, 98, 58, step_px=1.00)
            css = film_css + f"""
            .hero-wrap {{
              position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; z-index: 25;
            }}
            .sq-line {{
              font-size: {sq_sz}px; line-height: 1.08;
              transform: scaleY(0.92) skewX(-3deg); transform-origin: center center;
            }}
            """
            body = f'<img class="bg-img" src="{bg_uri}" alt=""><div class="film-grade"></div><div class="hero-wrap"><div class="film-line sq-line film-heavy">{copy_info["sq_html"]}</div></div>'
            return _build_page_html(body, css, ff_css, grain_opacity=0.075, extra_defs=HALATION_SVG_DEFS)

        if fmt == "xhs_3x4":
            l1_sz = _fit_size(l1_v, 790, 108, 60, step_px=1.02)
            l2_sz = _fit_size(l2_v + 0.6, 730, 104, 54, step_px=1.02)
            ind = min(68, max(40, int(900 * 0.068)))
            sub_ind = ind + 130
            sub_sz = 30 if len(copy_info["sub"]) <= 34 else 26
            css = film_css + f"""
            .hero-wrap {{
              position: absolute; left: 52px; right: 36px; top: 51%; transform: translateY(-50%);
              display: flex; flex-direction: column; align-items: flex-start; gap: 2px; z-index: 25;
            }}
            .l1 {{ font-size: {l1_sz}px; line-height: 1.06; }}
            .l2 {{ font-size: {l2_sz}px; line-height: 1.06; margin-left: {ind}px; }}
            .sub {{ font-size: {sub_sz}px; line-height: 1.2; margin-left: {sub_ind}px; margin-top: 0px; }}
            """
        else:
            l1_sz = _fit_size(l1_v, 1020, 92, 50, step_px=1.02)
            l2_sz = _fit_size(l2_v + 0.6, 940, 88, 46, step_px=1.02)
            ind = 62
            sub_ind = ind + 116
            sub_sz = 26 if len(copy_info["sub"]) <= 36 else 22
            css = film_css + f"""
            .hero-wrap {{
              position: absolute; left: 68px; right: 48px; top: 50%; transform: translateY(-50%);
              display: flex; flex-direction: column; align-items: flex-start; gap: 0px; z-index: 25;
            }}
            .l1 {{ font-size: {l1_sz}px; line-height: 1.06; }}
            .l2 {{ font-size: {l2_sz}px; line-height: 1.06; margin-left: {ind}px; }}
            .sub {{ font-size: {sub_sz}px; line-height: 1.2; margin-left: {sub_ind}px; margin-top: 0px; }}
            """

        l2_html = f'<div class="film-line l2 film-heavy">-{copy_info["l2_html"]}</div>' if has_l2 else ""
        sub_html = f'<div class="film-sub sub">{copy_info["sub_html"]}</div>' if copy_info["sub_html"] else ""
        body = f'<img class="bg-img" src="{bg_uri}" alt=""><div class="film-grade"></div><div class="hero-wrap"><div class="film-line l1 film-heavy">{copy_info["l1_html"]}</div>{l2_html}{sub_html}</div>'
        return _build_page_html(body, css, ff_css, grain_opacity=0.075, extra_defs=HALATION_SVG_DEFS)

    raise ValueError(f"Unsupported template '{tpl}' / format '{fmt}'")


def _render_chrome_job(job: tuple[str, str, int, int, pathlib.Path, str]) -> tuple[str, str, pathlib.Path, tuple[int, int]]:
    tpl, fmt, w, h, out_path, html_str = job
    chrome = find_chrome()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as profile_dir:
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
            tmp.write(html_str)
            tmp_path = pathlib.Path(tmp.name)
        try:
            cmd = [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--hide-scrollbars",
                f"--user-data-dir={profile_dir}",
                "--force-device-scale-factor=2",
                f"--window-size={w},{h}",
                f"--screenshot={out_path}",
                tmp_path.as_uri(),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if res.returncode != 0 or not out_path.exists():
                raise RuntimeError(f"Chrome failed for {out_path.name}: {res.stderr.strip()[-400:]}")
        finally:
            tmp_path.unlink(missing_ok=True)

    with Image.open(out_path) as im:
        actual = im.size
    expected = (w * 2, h * 2)
    if actual != expected:
        raise RuntimeError(f"Unexpected dimensions for {out_path.name}: got {actual}, expected {expected}")
    return tpl, fmt, out_path, actual


def resolve_assets(source_dir: pathlib.Path) -> dict[str, pathlib.Path]:
    """Locate xhs_3x4, wechat_2.35x1, and square_1x1 collage images inside a directory."""
    candidates = {
        "xhs_3x4": ("xhs_3x4.jpg", "xhs_3x4.png"),
        "wechat_235x1": ("wechat_2.35x1.jpg", "wechat_2.35x1.png", "wechat_235x1.jpg", "wechat_235x1.png"),
        "share_1x1": ("square_1x1.jpg", "square_1x1.png", "master.png", "share_1x1.jpg"),
    }
    found: dict[str, pathlib.Path] = {}
    for fmt, names in candidates.items():
        for name in names:
            p = source_dir / name
            if p.exists():
                found[fmt] = p
                break
        if fmt not in found:
            raise FileNotFoundError(
                f"找不到底图 {fmt}（在 {source_dir} 下查找 {' / '.join(names)}）"
            )
    return found


def render_poster_set(
    assets: dict[str, pathlib.Path],
    title: str,
    out_dir: pathlib.Path,
    *,
    subtitle: str = "",
    short_title: str = "",
    template: str = "auto",
    force_t3: bool = False,
    t1_pos: str | None = None,
    allow_font_download: bool = True,
) -> dict[str, Any]:
    """Run color_guard, route templates, render 2x PNG covers, and write poster_meta.json."""
    out_dir = out_dir.resolve()
    poster_dir = out_dir / "poster"
    poster_dir.mkdir(parents=True, exist_ok=True)

    tpl_key = TEMPLATE_ALIASES.get(template.lower())
    if not tpl_key:
        raise ValueError(f"Unknown template '{template}'. Choose from: auto, t1, t2a, t3, all.")

    t1_zone, t1_box = _choose_t1_zone(assets["xhs_3x4"], t1_pos=t1_pos)
    boxes = {
        "t1_strip": t1_box,
        "t2a_scrim_clean": (0.0, 0.40, 1.0, 0.64),
        "t3_film_yellow": (0.05, 0.34, 0.85, 0.60),
    }

    with Image.open(assets["xhs_3x4"]) as xhs_im:
        cg = color_guard.evaluate_templates(xhs_im, boxes)

    t3_verdict = cg["t3_film_yellow"]
    if tpl_key == "auto":
        if t3_verdict["status"] == "pass" and t3_verdict["score"] >= 80:
            templates_to_render = ["t3_film_yellow"]
        else:
            templates_to_render = ["t1_strip"]
        active_tpl = templates_to_render[0]
    elif tpl_key == "all":
        templates_to_render = list(ALL_TEMPLATES)
        if t3_verdict["status"] == "pass" and t3_verdict["score"] >= 80:
            active_tpl = "t3_film_yellow"
        else:
            active_tpl = "t1_strip"
    else:
        if tpl_key == "t3_film_yellow" and t3_verdict["status"] == "reject" and not force_t3:
            raise ValueError(
                f"Color Guard 已拦截 T3（老电影亮黄无底框）：{t3_verdict['reason_zh']}。\n"
                "建议改用 `--template t1` 或 `--template t2a`（或 `--template all` 并排对照；若确需强制输出可加 `--force-t3`）。"
            )
        templates_to_render = [tpl_key]
        active_tpl = tpl_key

    font_keys = ["sans", "latin_cond", "film_heavy"]
    finfo = fonts.ensure_fonts(font_keys, allow_download=allow_font_download)
    ff_css = fonts.font_face_css(finfo, inline_b64=False)
    copy_info = parse_title(title, subtitle=subtitle, short_title=short_title)

    bg_uris = {fmt: path.resolve().as_uri() for fmt, path in assets.items()}
    jobs: list[tuple[str, str, int, int, pathlib.Path, str]] = []
    for tpl in templates_to_render:
        for fmt, (_, w, h) in FORMATS.items():
            out_png = poster_dir / f"{tpl}_{fmt}.png"
            html_str = render_template_html(copy_info, tpl, fmt, bg_uris[fmt], ff_css, cg, t1_zone=t1_zone)
            jobs.append((tpl, fmt, w, h, out_png, html_str))

    rendered: dict[str, dict[str, str]] = {tpl: {} for tpl in templates_to_render}
    sizes_px: dict[str, list[int]] = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for tpl, fmt, out_path, actual_sz in pool.map(_render_chrome_job, jobs):
            rendered[tpl][fmt] = str(out_path.relative_to(out_dir)).replace("\\", "/")
            sizes_px[fmt] = list(actual_sz)

    used_font_keys = ["sans"] + (["latin_cond"] if "t3_film_yellow" in templates_to_render and copy_info["sub"] else [])
    meta: dict[str, Any] = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "title": copy_info["raw_title"],
        "l1": copy_info["l1"],
        "l2": copy_info["l2"],
        "subtitle": copy_info["sub"],
        "short_title": copy_info["sq"],
        "active_template": active_tpl,
        "rendered_templates": templates_to_render,
        "t1_zone": t1_zone,
        "files": rendered,
        "sizes_px": sizes_px,
        "source_assets": {k: str(v.resolve()) for k, v in assets.items()},
        "color_guard": cg,
        "fonts": [
            {
                "key": v["key"],
                "display_name": v["display_name"],
                "licence": v["licence"],
                "source": v["source"],
                "author": v["author"],
                "cached": bool(v.get("path")),
                "error": v.get("error"),
            }
            for k, v in finfo.items()
            if k in used_font_keys or k == "sans"
        ],
        "font_credits_zh": fonts.font_credits_md(used_font_keys, lang="zh"),
        "font_credits_en": fonts.font_credits_md(used_font_keys, lang="en"),
    }
    (out_dir / "poster_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta
