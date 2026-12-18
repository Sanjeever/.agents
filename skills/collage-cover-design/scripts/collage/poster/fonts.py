"""Open-source (SIL OFL 1.1) typography font manager for collage-cover-design.

Downloads pinned OFL 1.1 font binaries on demand to a user cache directory
(~/.cache/collage-cover-design/fonts or $COLLAGE_FONT_DIR) so the skill repository
stays lightweight and 100% license-clean without committing font binaries.
"""
from __future__ import annotations

import base64
import os
import pathlib
import ssl
import urllib.request
from typing import Any

try:
    import certifi
    _CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # pragma: no cover
    _CTX = ssl.create_default_context()

UA = {"User-Agent": "collage-cover-design/0.2 (open-source agent skill)"}

FONT_SPECS: dict[str, dict[str, str]] = {
    "noto_sans_sc": {
        "family": "NotoSansSCLocal",
        "display_name": "Noto Sans SC (Variable 100–900)",
        "filename": "NotoSansSC-wght.ttf",
        "url": "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
        "weight_range": "100 900",
        "licence": "SIL Open Font License 1.1",
        "source": "https://github.com/google/fonts/tree/main/ofl/notosanssc",
        "author": "Google / Adobe (Source Han Sans)",
    },
    "oswald": {
        "family": "OswaldLocal",
        "display_name": "Oswald Condensed (Variable 200–700)",
        "filename": "Oswald-wght.ttf",
        "url": "https://raw.githubusercontent.com/google/fonts/main/ofl/oswald/Oswald%5Bwght%5D.ttf",
        "weight_range": "200 700",
        "licence": "SIL Open Font License 1.1",
        "source": "https://github.com/google/fonts/tree/main/ofl/oswald",
        "author": "Vernon Adams / Kalapi Gajjar / Cyreal",
    },
    "douyin_sans": {
        "family": "DouyinSansLocal",
        "display_name": "Douyin Sans (抖音美好体)",
        "filename": "DouyinSansBold.ttf",
        "url": "https://raw.githubusercontent.com/bytedance/fonts/main/DouyinSans/DouyinSansBold.ttf",
        "weight_range": "400 900",
        "licence": "SIL Open Font License 1.1",
        "source": "https://github.com/bytedance/fonts",
        "author": "ByteDance Brand Creative Center & Founder Type",
    },
    "zcool_huangyou": {
        "family": "ZCOOLHuangYouLocal",
        "display_name": "ZCOOL QingKe HuangYou (站酷庆科黄油体)",
        "filename": "ZCOOLQingKeHuangYou-Regular.ttf",
        "url": "https://raw.githubusercontent.com/google/fonts/main/ofl/zcoolqingkehuangyou/ZCOOLQingKeHuangYou-Regular.ttf",
        "weight_range": "400 900",
        "licence": "SIL Open Font License 1.1",
        "source": "https://github.com/google/fonts/tree/main/ofl/zcoolqingkehuangyou",
        "author": "Zheng Qingke (郑庆科)",
    },
}

# Locked default aliases; verified visually across T1, T2a, and T3 (A/B/C comparison).
# Noto Sans SC Variable (weight 900) delivers crisp heavy block strokes + full CJK coverage.
FONT_ALIASES: dict[str, str] = {
    "sans": "noto_sans_sc",
    "latin_cond": "oswald",
    "film_heavy": "noto_sans_sc",
}


def cache_dir() -> pathlib.Path:
    raw = os.environ.get("COLLAGE_FONT_DIR")
    if raw:
        return pathlib.Path(raw).expanduser().resolve()
    return (pathlib.Path.home() / ".cache" / "collage-cover-design" / "fonts").resolve()


def resolve_key(key: str) -> str:
    return FONT_ALIASES.get(key, key)


def ensure_fonts(keys: list[str] | tuple[str, ...], allow_download: bool = True, timeout: int = 30) -> dict[str, dict[str, Any]]:
    """Ensure requested fonts exist in the local cache, downloading OFL 1.1 binaries if needed."""
    cdir = cache_dir()
    if allow_download:
        cdir.mkdir(parents=True, exist_ok=True)
    out: dict[str, dict[str, Any]] = {}
    for raw_key in keys:
        k = resolve_key(raw_key)
        spec = FONT_SPECS.get(k)
        if not spec:
            raise KeyError(f"Unknown font spec key: {raw_key}")
        dest = cdir / spec["filename"]
        err = None
        if not (dest.exists() and dest.stat().st_size > 10_000):
            if allow_download:
                tmp = dest.with_suffix(".tmp")
                try:
                    req = urllib.request.Request(spec["url"], headers=UA)
                    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
                        data = r.read()
                    if len(data) < 10_000:
                        raise RuntimeError(f"Downloaded font too small ({len(data)} bytes)")
                    tmp.write_bytes(data)
                    tmp.replace(dest)
                except Exception as ex:
                    tmp.unlink(missing_ok=True)
                    err = f"{type(ex).__name__}: {ex}"[:160]
            else:
                err = "not cached locally (offline mode)"
        out[raw_key] = {
            **spec,
            "key": k,
            "path": dest if (dest.exists() and dest.stat().st_size > 10_000) else None,
            "error": err,
        }
    return out


def font_face_css(fonts_info: dict[str, dict[str, Any]], inline_b64: bool = False) -> str:
    """Build @font-face rules for all resolved local font files."""
    seen: set[str] = set()
    rules: list[str] = []
    for info in fonts_info.values():
        fam = info["family"]
        p = info.get("path")
        if not p or fam in seen:
            continue
        seen.add(fam)
        path = pathlib.Path(p)
        if inline_b64:
            uri = f"data:font/ttf;base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"
        else:
            uri = path.as_uri()
        rules.append(
            f'@font-face {{\n'
            f'  font-family: "{fam}";\n'
            f'  src: url("{uri}") format("truetype");\n'
            f'  font-weight: {info["weight_range"]};\n'
            f'  font-style: normal;\n'
            f'}}'
        )
    return "\n".join(rules)


def font_credits_md(used_keys: list[str] | tuple[str, ...], lang: str = "zh") -> str:
    """Render Markdown attribution lines for open-source fonts used in the poster."""
    seen: set[str] = set()
    lines: list[str] = []
    for raw_key in used_keys:
        k = resolve_key(raw_key)
        if k in seen or k not in FONT_SPECS:
            continue
        seen.add(k)
        s = FONT_SPECS[k]
        if lang == "en":
            lines.append(f"- **{s['display_name']}** — {s['author']}, {s['licence']}, <{s['source']}>")
        else:
            lines.append(f"- **{s['display_name']}**：{s['author']}，{s['licence']}，<{s['source']}>")
    return "\n".join(lines)
