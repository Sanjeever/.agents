"""Standalone 5-screen high-fidelity mobile UI preview generator for collage-cover-design.

Reuses the locked 390x844 iOS screen architecture (Xiaohongshu Feed, Xiaohongshu Detail,
WeChat Subscription Feed, WeChat Chat Share Card, WeChat Moments Link Strip) so every
poster run can be verified inside realistic mobile platform contexts with relative paths.
"""
from __future__ import annotations

import html as html_lib
import json
import os
import pathlib
import re
from typing import Any

from . import renderer

# Lightweight inline SVG placeholders for neighbor feed cards so poster_preview.html has
# zero external asset dependencies and works standalone from any local folder or GitHub Pages.
_NEIGHBOR_ART_BOOK = (
    "data:image/svg+xml;utf8,"
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 300 300'>"
    "<rect width='300' height='300' fill='%23EBE5D8'/>"
    "<rect x='34' y='34' width='112' height='232' fill='%2325313D'/>"
    "<rect x='146' y='34' width='120' height='232' fill='%23D6CEBE'/>"
    "<circle cx='146' cy='150' r='54' fill='%23C95A3A'/>"
    "<line x1='34' y1='150' x2='266' y2='150' stroke='%23EBE5D8' stroke-width='3'/>"
    "</svg>"
)

_NEIGHBOR_ART_WATCH = (
    "data:image/svg+xml;utf8,"
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400 300'>"
    "<rect width='400' height='300' fill='%23232A30'/>"
    "<circle cx='200' cy='150' r='92' fill='none' stroke='%23D4C8B4' stroke-width='2.5'/>"
    "<circle cx='200' cy='150' r='64' fill='none' stroke='%238C8272' stroke-width='1.5' stroke-dasharray='6 5'/>"
    "<circle cx='200' cy='150' r='16' fill='%23D4963D'/>"
    "<line x1='80' y1='150' x2='320' y2='150' stroke='%23D4C8B4' stroke-opacity='0.45' stroke-width='1.5'/>"
    "</svg>"
)

_NEIGHBOR_ART_WX = (
    "data:image/svg+xml;utf8,"
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 705 300'>"
    "<rect width='705' height='300' fill='%231E252D'/>"
    "<rect x='0' y='0' width='240' height='300' fill='%23CFC7B8'/>"
    "<rect x='240' y='0' width='230' height='300' fill='%2333414E'/>"
    "<circle cx='470' cy='150' r='82' fill='%23D6693B' fill-opacity='0.88'/>"
    "<path d='M0 210 Q 350 110 705 185' fill='none' stroke='%23EAE4D7' stroke-width='2.5'/>"
    "</svg>"
)

_STATUS_TEXT = {
    "pass": "色彩算法 · 推荐通过",
    "warn": "色彩算法 · 谨慎使用",
    "reject": "色彩算法 · 已拦截不建议",
}


def _clean_display_title(meta: dict[str, Any]) -> str:
    raw = str(meta.get("title", "")).strip()
    if "|" not in raw and "\n" not in raw:
        return raw
    l1 = str(meta.get("l1", "")).strip()
    l2 = str(meta.get("l2", "")).strip()
    if l1 and l2:
        if l1.endswith(("：", ":", "，", ",", "？", "！", "—")):
            return f"{l1}{l2}"
        return f"{l1}，{l2}"
    return re.sub(r"\s*[|\n]+\s*", " ", raw).strip()


def _base_css() -> str:
    return """
  :root {
    --studio-bg: #ECEAE4;
    --studio-panel: #FFFFFF;
    --studio-ink: #171819;
    --studio-muted: #66635D;
    --studio-border: #DCD7CC;
    --xhs-red: #FF2442;
    --wx-bg: #EDEDED;
    --wx-green: #07C160;
    --wx-bubble-green: #95EC69;
    --wx-link: #576B95;
    --phone-scale: 0.74;
  }
  *, *::before, *::after { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; background: var(--studio-bg); color: var(--studio-ink);
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "SF Pro Text", "Hiragino Sans GB", "Helvetica Neue", sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  .studio-bar {
    position: sticky; top: 0; z-index: 200;
    background: rgba(255, 255, 255, 0.94); backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--studio-border); padding: 12px 24px;
  }
  .studio-inner { max-width: 1800px; margin: 0 auto; display: flex; flex-direction: column; gap: 10px; }
  .bar-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
  .brand { display: flex; align-items: baseline; gap: 10px; }
  .brand h1 { font-size: 16px; font-weight: 700; margin: 0; letter-spacing: -0.01em; }
  .brand span { font-size: 12px; color: var(--studio-muted); }
  .pill-group { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .pill-label { font-size: 12px; color: var(--studio-muted); margin-right: 4px; font-weight: 500; }
  .pill {
    border: 1px solid var(--studio-border); background: #F7F5F0; color: var(--studio-ink);
    padding: 5px 12px; border-radius: 999px; font-size: 12px; font-weight: 600;
    cursor: pointer; text-decoration: none; transition: all 0.15s ease;
  }
  .pill:hover { background: #ECE8DE; }
  .pill.active { background: var(--studio-ink); color: #FFF; border-color: var(--studio-ink); }
  .jump-link {
    font-size: 12px; color: #3A3834; text-decoration: none; background: #F4F2EC;
    border: 1px solid #E3DED4; padding: 4px 10px; border-radius: 6px;
  }
  .jump-link:hover { background: #E7E2D7; }
  .controls-row {
    display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
    padding-top: 8px; border-top: 1px solid #EFECE4;
  }
  .ctrl-item { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--studio-muted); }
  .ctrl-input {
    border: 1px solid var(--studio-border); background: #FAF9F6; border-radius: 6px;
    padding: 5px 10px; font-size: 12px; color: var(--studio-ink); width: 340px; font-family: inherit;
  }
  .cg-bar {
    display: flex; align-items: center; gap: 10px; padding: 7px 12px;
    border-radius: 8px; background: #F6F4EE; border: 1px solid #E2DDD2; font-size: 12px; flex-wrap: wrap;
  }
  .cg-bar.pass { background: #EEF7F0; border-color: #BFE2C8; }
  .cg-bar.warn { background: #FFF8E6; border-color: #F0D68A; }
  .cg-bar.reject { background: #FDEEEC; border-color: #F0BEB8; }
  .cg-badge { font-weight: 700; padding: 2px 9px; border-radius: 999px; font-size: 11px; flex-shrink: 0; }
  .cg-badge.pass { background: #1E7E3E; color: #FFF; }
  .cg-badge.warn { background: #B87400; color: #FFF; }
  .cg-badge.reject { background: #C93022; color: #FFF; }
  .cg-reason { color: #222; font-weight: 500; }
  .cg-metrics {
    margin-left: auto; display: flex; gap: 10px;
    font-family: "SF Mono", Menlo, monospace; font-size: 11px; color: #55524C; flex-wrap: wrap;
  }
  .tpl-dot {
    display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 5px; vertical-align: middle;
  }
  .tpl-dot.pass { background: #26A65B; }
  .tpl-dot.warn { background: #E69A00; }
  .tpl-dot.reject { background: #E2483D; }

  .stage { max-width: 1880px; margin: 0 auto; padding: 24px 20px 64px 20px; }
  .stage-grid { display: flex; flex-wrap: wrap; gap: 24px 16px; justify-content: center; align-items: flex-start; }
  .screen-slot { display: flex; flex-direction: column; align-items: center; gap: 10px; }
  .screen-caption {
    width: calc(390px * var(--phone-scale) + 16px * var(--phone-scale));
    display: flex; justify-content: space-between; align-items: baseline; gap: 6px; white-space: nowrap;
  }
  .screen-caption strong { font-size: 12px; color: var(--studio-ink); }
  .screen-caption span { color: var(--studio-muted); font-size: 10.5px; }

  .phone-outer { width: calc(412px * var(--phone-scale)); height: calc(866px * var(--phone-scale)); position: relative; flex-shrink: 0; }
  .phone-bezel {
    width: 412px; height: 866px; transform: scale(var(--phone-scale)); transform-origin: top left;
    background: #1B1C1E; border-radius: 52px; padding: 11px;
    box-shadow: 0 22px 48px rgba(0, 0, 0, 0.16), 0 2px 6px rgba(0, 0, 0, 0.12), inset 0 0 0 1.5px #3A3C40;
    position: relative;
  }
  .phone-screen {
    width: 390px; height: 844px; border-radius: 42px; overflow: hidden;
    position: relative; background: #FFFFFF; display: flex; flex-direction: column;
  }
  .dynamic-island {
    position: absolute; top: 11px; left: 50%; transform: translateX(-50%);
    width: 118px; height: 33px; border-radius: 20px; background: #0B0B0C; z-index: 60; pointer-events: none;
  }
  .ios-status {
    height: 50px; padding: 15px 24px 0 26px; display: flex; align-items: center; justify-content: space-between;
    font-size: 15px; font-weight: 600; letter-spacing: -0.02em; flex-shrink: 0; z-index: 50; position: relative;
  }
  .ios-status-icons { display: flex; align-items: center; gap: 6px; }
  .home-indicator {
    position: absolute; bottom: 8px; left: 50%; transform: translateX(-50%);
    width: 134px; height: 5px; border-radius: 3px; background: #111111; z-index: 70; pointer-events: none;
  }

  .xhs-screen { background: #FFFFFF; color: #1F1F1F; }
  .xhs-top-nav { height: 40px; padding: 0 14px; display: flex; align-items: center; justify-content: space-between; background: #FFF; flex-shrink: 0; }
  .xhs-tabs { display: flex; align-items: center; gap: 20px; font-size: 16px; color: #8E8E93; font-weight: 500; }
  .xhs-tab-active { color: #1F1F1F; font-weight: 700; position: relative; }
  .xhs-tab-active::after {
    content: ""; position: absolute; left: 4px; right: 4px; bottom: -6px; height: 2.5px; border-radius: 2px; background: var(--xhs-red);
  }
  .xhs-channels {
    height: 34px; padding: 0 14px; display: flex; align-items: center; gap: 16px; font-size: 13.5px; color: #777;
    background: #FFF; border-bottom: 0.5px solid #F0F0F0; flex-shrink: 0; overflow: hidden; white-space: nowrap;
  }
  .xhs-channels .ch-active { color: #1F1F1F; font-weight: 600; }
  .xhs-masonry { flex: 1; background: #F6F6F6; padding: 6px 6px 0 6px; display: grid; grid-template-columns: 1fr 1fr; gap: 6px; align-items: start; overflow: hidden; }
  .xhs-col { display: flex; flex-direction: column; gap: 6px; }
  .xhs-card { background: #FFF; border-radius: 7px; overflow: hidden; }
  .xhs-card-media { width: 100%; position: relative; overflow: hidden; background: #EAEAEA; }
  .xhs-card-media img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .xhs-card-body { padding: 8px 9px 9px 9px; }
  .xhs-card-title {
    font-size: 13px; font-weight: 500; line-height: 1.38; color: #1F1F1F;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; margin-bottom: 7px;
  }
  .xhs-card-foot { display: flex; align-items: center; justify-content: space-between; font-size: 11px; color: #8C8C8C; }
  .xhs-author { display: flex; align-items: center; gap: 5px; min-width: 0; }
  .xhs-ava {
    width: 17px; height: 17px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center;
    font-size: 9px; font-weight: 700; color: #FFF; flex-shrink: 0;
  }
  .xhs-author span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .xhs-likes { display: inline-flex; align-items: center; gap: 3px; flex-shrink: 0; }
  .xhs-synth-ganhuo {
    aspect-ratio: 3 / 4; background: #F6EFD9; padding: 16px 14px; display: flex; flex-direction: column; justify-content: space-between; color: #1A1A1A;
  }
  .xhs-synth-tag { align-self: flex-start; background: #E8342A; color: #FFF; font-size: 10px; font-weight: 700; padding: 3px 7px; border-radius: 3px; }
  .xhs-synth-h { font-size: 19px; font-weight: 800; line-height: 1.28; color: #161616; }
  .xhs-synth-h mark { background: #FFE24A; color: #161616; padding: 0 3px; }
  .xhs-synth-list { font-size: 11px; line-height: 1.5; color: #4A4439; border-top: 1px solid #DFD5BC; padding-top: 8px; }
  .xhs-tabbar {
    height: 76px; padding: 8px 18px 22px 18px; background: #FFFFFF; border-top: 0.5px solid #ECECEC;
    display: flex; align-items: center; justify-content: space-between; font-size: 15px; color: #8E8E93; font-weight: 500; flex-shrink: 0;
  }
  .xhs-tabbar .active { color: #1F1F1F; font-weight: 700; }
  .xhs-plus-btn {
    width: 40px; height: 30px; border-radius: 9px; background: var(--xhs-red); color: #FFF;
    display: flex; align-items: center; justify-content: center; font-size: 21px; font-weight: 400; line-height: 1;
  }
  .xhs-msg-wrap { position: relative; }
  .xhs-red-dot { position: absolute; top: -1px; right: -6px; width: 6px; height: 6px; border-radius: 50%; background: var(--xhs-red); }

  .xhs-detail-nav { height: 44px; padding: 0 14px; display: flex; align-items: center; justify-content: space-between; background: #FFF; flex-shrink: 0; }
  .xhs-detail-author { display: flex; align-items: center; gap: 8px; }
  .xhs-detail-ava {
    width: 30px; height: 30px; border-radius: 50%; background: #1C272B; color: #F2EDE3;
    display: flex; align-items: center; justify-content: center; font-size: 13px; font-weight: 700;
  }
  .xhs-detail-name { font-size: 14px; font-weight: 600; color: #222; }
  .xhs-detail-right { display: flex; align-items: center; gap: 12px; }
  .xhs-follow-btn { border: 1px solid var(--xhs-red); color: var(--xhs-red); font-size: 12px; font-weight: 600; padding: 4px 13px; border-radius: 999px; }
  .xhs-detail-hero { width: 390px; height: 520px; position: relative; background: #EFEFEF; flex-shrink: 0; overflow: hidden; }
  .xhs-detail-hero img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .xhs-page-pill {
    position: absolute; top: 12px; right: 12px; background: rgba(0, 0, 0, 0.42); color: #FFF;
    font-size: 11px; font-weight: 500; padding: 3px 9px; border-radius: 999px; letter-spacing: 0.04em;
  }
  .xhs-dots { height: 20px; display: flex; align-items: center; justify-content: center; gap: 5px; flex-shrink: 0; }
  .xhs-dots i { width: 4.5px; height: 4.5px; border-radius: 50%; background: #D9D9D9; display: block; }
  .xhs-dots i.on { background: var(--xhs-red); width: 5.5px; height: 5.5px; }
  .xhs-detail-body { flex: 1; padding: 2px 16px 8px 16px; overflow: hidden; }
  .xhs-detail-h1 { font-size: 15.5px; font-weight: 700; line-height: 1.38; color: #1A1A1A; margin-bottom: 5px; }
  .xhs-detail-p {
    font-size: 13px; line-height: 1.5; color: #333; margin-bottom: 5px;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
  }
  .xhs-detail-tags { font-size: 12.5px; color: #3B5F8F; margin-bottom: 4px; }
  .xhs-detail-time { font-size: 11px; color: #999; }
  .xhs-detail-footer {
    height: 76px; padding: 8px 14px 24px 14px; border-top: 0.5px solid #EBEBEB; background: #FFF;
    display: flex; align-items: center; gap: 14px; flex-shrink: 0;
  }
  .xhs-comment-pill {
    flex: 1; height: 34px; border-radius: 999px; background: #F4F4F4; padding: 0 14px;
    display: flex; align-items: center; font-size: 13px; color: #8E8E93;
  }
  .xhs-act { display: flex; align-items: center; gap: 4px; font-size: 12.5px; font-weight: 600; color: #2B2B2B; }

  .wx-screen { background: var(--wx-bg); color: #181818; }
  .wx-nav { height: 44px; padding: 0 14px; display: flex; align-items: center; justify-content: space-between; background: var(--wx-bg); flex-shrink: 0; }
  .wx-nav-title { font-size: 16.5px; font-weight: 600; color: #111; }
  .wx-nav-actions { display: flex; align-items: center; gap: 14px; }
  .wx-feed-scroll { flex: 1; padding: 4px 12px 24px 12px; display: flex; flex-direction: column; gap: 10px; overflow: hidden; }
  .wx-frequent { background: #FFF; border-radius: 10px; padding: 10px 12px 11px 12px; }
  .wx-freq-head { font-size: 12px; color: #777; margin-bottom: 9px; }
  .wx-freq-row { display: flex; justify-content: space-between; gap: 6px; }
  .wx-freq-item { display: flex; flex-direction: column; align-items: center; gap: 5px; width: 60px; }
  .wx-freq-ava {
    width: 42px; height: 42px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
    font-size: 15px; font-weight: 700; color: #FFF; position: relative;
  }
  .wx-freq-ava.ring { box-shadow: 0 0 0 2px #FFF, 0 0 0 3.5px var(--wx-green); }
  .wx-freq-name { font-size: 11px; color: #444; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 62px; text-align: center; }
  .wx-oa-card { background: #FFF; border-radius: 10px; overflow: hidden; }
  .wx-oa-head { height: 42px; padding: 0 12px; display: flex; align-items: center; justify-content: space-between; }
  .wx-oa-left { display: flex; align-items: center; gap: 8px; }
  .wx-oa-ava {
    width: 24px; height: 24px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
    font-size: 11px; font-weight: 700; color: #FFF;
  }
  .wx-oa-name { font-size: 13.5px; font-weight: 500; color: #222; }
  .wx-oa-time { font-size: 12px; color: #999; margin-left: 2px; }
  .wx-oa-hero { width: 100%; height: 156px; overflow: hidden; background: #E4E4E4; }
  .wx-oa-hero img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .wx-oa-hero-title { padding: 10px 13px 11px 13px; font-size: 15px; font-weight: 600; line-height: 1.4; color: #181818; }
  .wx-oa-subitem {
    border-top: 0.5px solid #EBEBEB; padding: 10px 14px; display: flex; align-items: center; justify-content: space-between; gap: 12px;
  }
  .wx-oa-sub-title {
    font-size: 14.5px; line-height: 1.42; color: #1D1D1D; flex: 1;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
  }
  .wx-oa-sub-thumb { width: 50px; height: 50px; border-radius: 3px; overflow: hidden; flex-shrink: 0; background: #EAEAEA; }
  .wx-oa-sub-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }

  .wx-chat-nav {
    height: 44px; padding: 0 14px; display: flex; align-items: center; justify-content: space-between;
    border-bottom: 0.5px solid #DCDCDC; background: var(--wx-bg); flex-shrink: 0;
  }
  .wx-chat-back { display: flex; align-items: center; gap: 3px; font-size: 15px; color: #111; }
  .wx-unread-pill { background: #DADADA; color: #181818; font-size: 12px; font-weight: 600; padding: 1px 7px; border-radius: 999px; }
  .wx-chat-body { flex: 1; padding: 14px 12px; display: flex; flex-direction: column; gap: 16px; overflow: hidden; }
  .wx-time-stamp { align-self: center; font-size: 12px; color: #999; margin: 2px 0; }
  .wx-msg-row { display: flex; align-items: flex-start; gap: 10px; }
  .wx-msg-row.me { flex-direction: row-reverse; }
  .wx-msg-ava {
    width: 40px; height: 40px; border-radius: 5px; display: flex; align-items: center; justify-content: center;
    font-size: 15px; font-weight: 600; color: #FFF; flex-shrink: 0;
  }
  .wx-msg-col { display: flex; flex-direction: column; gap: 4px; max-width: 262px; }
  .wx-msg-sender { font-size: 11px; color: #888; padding-left: 2px; }
  .wx-bubble { background: #FFFFFF; padding: 10px 12px; border-radius: 6px; font-size: 15.5px; line-height: 1.45; color: #181818; }
  .wx-bubble.me { background: var(--wx-bubble-green); }
  .wx-share-card { width: 252px; background: #FFFFFF; border-radius: 6px; padding: 12px 12px 8px 12px; }
  .wx-share-title {
    font-size: 15px; font-weight: 500; line-height: 1.38; color: #161616;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; margin-bottom: 7px;
  }
  .wx-share-mid { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; margin-bottom: 9px; }
  .wx-share-desc {
    font-size: 12px; line-height: 1.42; color: #8E8E8E; flex: 1;
    display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
  }
  .wx-share-thumb { width: 48px; height: 48px; border-radius: 2px; overflow: hidden; flex-shrink: 0; background: #EEE; }
  .wx-share-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .wx-share-foot { border-top: 0.5px solid #ECECEC; padding-top: 6px; display: flex; align-items: center; gap: 5px; font-size: 11px; color: #8D8D8D; }
  .wx-oa-mini {
    width: 12px; height: 12px; border-radius: 2px; background: #3B84E8; color: #FFF;
    display: inline-flex; align-items: center; justify-content: center; font-size: 8px; font-weight: 700;
  }
  .wx-composer {
    height: 82px; background: #F7F7F7; border-top: 0.5px solid #DCDCDC; padding: 8px 10px 26px 10px;
    display: flex; align-items: center; gap: 9px; flex-shrink: 0;
  }
  .wx-input-box { flex: 1; height: 36px; background: #FFFFFF; border-radius: 6px; }

  .wx-moments-screen { background: #FFFFFF; color: #181818; }
  .wx-moments-hero { height: 174px; background: linear-gradient(180deg, #272E34 0%, #3A4248 100%); position: relative; flex-shrink: 0; }
  .wx-moments-hero-bg { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; opacity: 0.55; }
  .wx-moments-nav { position: relative; z-index: 5; padding: 6px 14px; display: flex; align-items: center; justify-content: space-between; color: #FFF; }
  .wx-moments-me { position: absolute; right: 14px; bottom: -18px; display: flex; align-items: center; gap: 12px; z-index: 10; }
  .wx-moments-me-name { color: #FFF; font-size: 16px; font-weight: 600; text-shadow: 0 1px 4px rgba(0,0,0,0.45); margin-bottom: 14px; }
  .wx-moments-me-ava {
    width: 62px; height: 62px; border-radius: 7px; background: #1C272B; border: 2px solid #FFF; color: #F2EDE3;
    display: flex; align-items: center; justify-content: center; font-size: 20px; font-weight: 700;
  }
  .wx-moments-list { flex: 1; padding: 34px 14px 20px 14px; display: flex; flex-direction: column; gap: 18px; overflow: hidden; }
  .wx-moment-item { display: flex; align-items: flex-start; gap: 11px; padding-bottom: 16px; border-bottom: 0.5px solid #EEEEEE; }
  .wx-moment-ava {
    width: 40px; height: 40px; border-radius: 5px; display: flex; align-items: center; justify-content: center;
    font-size: 14px; font-weight: 600; color: #FFF; flex-shrink: 0;
  }
  .wx-moment-content { flex: 1; min-width: 0; }
  .wx-moment-nick { font-size: 15px; font-weight: 600; color: var(--wx-link); margin-bottom: 4px; }
  .wx-moment-text { font-size: 14.5px; line-height: 1.48; color: #1A1A1A; margin-bottom: 8px; }
  .wx-moment-link { background: #F5F5F5; padding: 5px 8px 5px 5px; display: flex; align-items: center; gap: 8px; margin-bottom: 9px; }
  .wx-moment-thumb { width: 44px; height: 44px; overflow: hidden; flex-shrink: 0; background: #E5E5E5; }
  .wx-moment-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .wx-moment-link-title {
    font-size: 13.5px; line-height: 1.35; color: #1F1F1F;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
  }
  .wx-moment-meta { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
  .wx-moment-time { font-size: 12px; color: #999; }
  .wx-moment-act {
    width: 30px; height: 20px; border-radius: 4px; background: #F5F5F5; color: var(--wx-link);
    display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 13px; letter-spacing: 1px;
  }
  .wx-moment-likes { background: #F7F7F7; border-radius: 4px; padding: 6px 9px; font-size: 13px; color: var(--wx-link); line-height: 1.4; }
  .wx-moment-photo { width: 170px; height: 170px; overflow: hidden; margin-bottom: 8px; }
  .wx-moment-photo img { width: 100%; height: 100%; object-fit: cover; display: block; }
"""


def _ios_status_bar(light: bool = False) -> str:
    fg = "#FFF" if light else "#111"
    op_rect = "0.5" if light else "0.38"
    op_cap = "0.6" if light else "0.45"
    style = ' style="color:#FFF;"' if light else ""
    return f"""<div class="ios-status"{style}>
      <span>9:41</span>
      <div class="ios-status-icons">
        <svg width="17" height="11" viewBox="0 0 17 11"><rect x="0" y="7" width="3" height="4" rx="0.8" fill="{fg}"/><rect x="4.5" y="5" width="3" height="6" rx="0.8" fill="{fg}"/><rect x="9" y="2.5" width="3" height="8.5" rx="0.8" fill="{fg}"/><rect x="13.5" y="0" width="3" height="11" rx="0.8" fill="{fg}"/></svg>
        <span style="font-size:11px;font-weight:700;">5G</span>
        <svg width="24" height="12" viewBox="0 0 24 12"><rect x="0.5" y="0.5" width="20" height="11" rx="3" stroke="{fg}" stroke-opacity="{op_rect}" fill="none"/><rect x="2" y="2" width="16" height="8" rx="1.5" fill="{fg}"/><path d="M22 4v4a1.5 1.5 0 0 0 0-4z" fill="{fg}" fill-opacity="{op_cap}"/></svg>
      </div>
    </div>"""


def build_preview_html(
    meta: dict[str, Any],
    out_path: pathlib.Path,
    *,
    author: str = "独立作者",
    excerpt: str = "",
) -> pathlib.Path:
    """Write a standalone 5-screen iOS preview HTML populated with the run's outputs."""
    out_path = out_path.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    active_tpl = meta["active_template"]
    rendered_tpls: list[str] = meta.get("rendered_templates") or [active_tpl]
    files = meta["files"]
    cg = meta.get("color_guard") or {}

    display_title = _clean_display_title(meta)
    subtitle = (meta.get("subtitle") or "").strip()
    body_excerpt = (
        excerpt.strip()
        or subtitle
        or f"围绕「{display_title}」展开的真实观察：为什么好的排版与视觉结构本身就是表达的一部分……"
    )
    author_name = author.strip() or "独立作者"
    ava_char = author_name[0]
    oa_name = f"{author_name}的笔记" if len(author_name) <= 4 else author_name

    init_imgs = files[active_tpl]
    source_assets = meta.get("source_assets") or {}
    clean_files: dict[str, str] = {}
    for fmt in ("wechat_235x1", "share_1x1"):
        src_p = source_assets.get(fmt)
        if src_p and pathlib.Path(src_p).exists():
            clean_files[fmt] = os.path.relpath(src_p, out_path.parent).replace("\\", "/")
    has_wx_clean = len(clean_files) == 2
    init_wx_mode = "clean" if has_wx_clean else "text"
    init_wx_src = clean_files["wechat_235x1"] if init_wx_mode == "clean" else init_imgs["wechat_235x1"]
    init_sq_src = clean_files["share_1x1"] if init_wx_mode == "clean" else init_imgs["share_1x1"]
    e = html_lib.escape

    tpl_buttons_html = ""
    for tpl in rendered_tpls:
        verdict = cg.get(tpl, {})
        st = verdict.get("status", "pass")
        label = renderer.TEMPLATE_LABELS.get(tpl, (tpl, tpl))[0]
        active_cls = " active" if tpl == active_tpl else ""
        tpl_buttons_html += f'<button class="pill{active_cls}" data-tpl="{e(tpl)}"><i class="tpl-dot {e(st)}"></i>{e(label)}</button>'

    init_cg = cg.get(active_tpl, {"status": "pass", "reason_zh": "", "metrics": {}})
    init_st = init_cg.get("status", "pass")
    init_m = init_cg.get("metrics") or {}
    init_metrics_html = (
        f"<span>P90饱和度: {init_m.get('p90_sat', '-')}</span>"
        f"<span>P90彩度: {init_m.get('p90_chroma', '-')}</span>"
        f"<span>缤纷占比: {round(init_m.get('vibrant_share', 0) * 100)}%</span>"
        f"<span>平均亮度: {init_m.get('mean_lum', '-')}</span>"
        f"<span>黄调冲突: {round(init_m.get('yellow_conflict', 0) * 100)}%</span>"
    )
    wx_toggle_html = (
        '<div class="pill-group" id="wx-mode-pills">'
        '<span class="pill-label">微信封面：</span>'
        '<button class="pill active" data-wx-mode="clean">无字原图（推荐）</button>'
        '<button class="pill" data-wx-mode="text">带字版</button>'
        '</div>'
        if has_wx_clean
        else ""
    )

    page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(display_title)} · 5 屏真实平台界面验收</title>
<style>{_base_css()}</style>
</head>
<body>
<header class="studio-bar">
  <div class="studio-inner">
    <div class="bar-row">
      <div class="brand">
        <h1>collage-cover-design · 5 屏高保真界面验收</h1>
        <span>iPhone 390×844 真实场景（小红书发现 / 详情 + 微信订阅号 / 聊天卡片 / 朋友圈）</span>
      </div>
      <div class="pill-group" id="tpl-pills">
        <span class="pill-label">当前模板：</span>
        {tpl_buttons_html}
      </div>
      <div class="pill-group">
        <span class="pill-label">缩放：</span>
        <button class="pill active" data-scale="0.74">五屏同框 (74%)</button>
        <button class="pill" data-scale="1">1:1 真实尺寸 (390px)</button>
      </div>
    </div>

    <div class="cg-bar {e(init_st)}" id="cg-bar">
      <span class="cg-badge {e(init_st)}" id="cg-badge">{e(_STATUS_TEXT.get(init_st, init_st))}</span>
      <span class="cg-reason" id="cg-reason">{e(init_cg.get('reason_zh', ''))}</span>
      <div class="cg-metrics" id="cg-metrics">{init_metrics_html}</div>
    </div>

    <div class="controls-row">
      <div class="ctrl-item">
        <span>文章标题预览：</span>
        <input class="ctrl-input" id="title-input" type="text" value="{e(display_title)}">
      </div>
      {wx_toggle_html}
      <div class="pill-group" style="margin-left:auto;">
        <a class="jump-link" href="#screen-1">① 小红书发现</a>
        <a class="jump-link" href="#screen-2">② 小红书详情</a>
        <a class="jump-link" href="#screen-3">③ 微信订阅号</a>
        <a class="jump-link" href="#screen-4">④ 微信聊天转发</a>
        <a class="jump-link" href="#screen-5">⑤ 微信朋友圈</a>
      </div>
    </div>
  </div>
</header>

<main class="stage">
  <div class="stage-grid">
    <!-- ① XIAOHONGSHU DISCOVERY -->
    <section class="screen-slot" id="screen-1">
      <div class="screen-caption"><strong>① 小红书「发现」瀑布流</strong><span>3:4 带字封面（推荐）</span></div>
      <div class="phone-outer"><div class="phone-bezel"><div class="phone-screen xhs-screen">
        <div class="dynamic-island"></div>
        {_ios_status_bar(False)}
        <div class="xhs-top-nav">
          <svg width="20" height="20" viewBox="0 0 20 20" fill="none"><path d="M3 5.5h14M3 10h14M3 14.5h10" stroke="#222" stroke-width="1.6" stroke-linecap="round"/></svg>
          <div class="xhs-tabs"><span>关注</span><span class="xhs-tab-active">发现</span><span>附近</span></div>
          <svg width="20" height="20" viewBox="0 0 20 20" fill="none"><circle cx="9" cy="9" r="5.5" stroke="#222" stroke-width="1.6"/><path d="M13.2 13.2L17 17" stroke="#222" stroke-width="1.6" stroke-linecap="round"/></svg>
        </div>
        <div class="xhs-channels"><span class="ch-active">推荐</span><span>职场</span><span>科技</span><span>商业</span><span>读书</span><span>效率</span><span>设计</span></div>
        <div class="xhs-masonry">
          <div class="xhs-col">
            <article class="xhs-card">
              <div class="xhs-card-media" style="aspect-ratio:3/4;"><img class="slot-xhs" src="{e(init_imgs['xhs_3x4'])}" alt="小红书 3:4 封面"></div>
              <div class="xhs-card-body">
                <div class="xhs-card-title js-article-title">{e(display_title)}</div>
                <div class="xhs-card-foot">
                  <div class="xhs-author"><span class="xhs-ava" style="background:#1C272B;">{e(ava_char)}</span><span>{e(author_name)}</span></div>
                  <span class="xhs-likes"><svg width="12" height="12" viewBox="0 0 16 16" fill="none"><path d="M8 13.7s-5.3-3.4-5.3-7.4A3.1 3.1 0 0 1 8 4.4a3.1 3.1 0 0 1 5.3 1.9c0 4-5.3 7.4-5.3 7.4z" stroke="#8C8C8C" stroke-width="1.3"/></svg>684</span>
                </div>
              </div>
            </article>
            <article class="xhs-card">
              <div class="xhs-card-media" style="aspect-ratio:1/1;"><img src="{_NEIGHBOR_ART_BOOK}" alt=""></div>
              <div class="xhs-card-body">
                <div class="xhs-card-title">重读《设计的日常》：为什么好工具从不吵闹</div>
                <div class="xhs-card-foot">
                  <div class="xhs-author"><span class="xhs-ava" style="background:#6A5C4D;">书</span><span>纸间笔记</span></div>
                  <span class="xhs-likes"><svg width="12" height="12" viewBox="0 0 16 16" fill="none"><path d="M8 13.7s-5.3-3.4-5.3-7.4A3.1 3.1 0 0 1 8 4.4a3.1 3.1 0 0 1 5.3 1.9c0 4-5.3 7.4-5.3 7.4z" stroke="#8C8C8C" stroke-width="1.3"/></svg>1.2万</span>
                </div>
              </div>
            </article>
          </div>
          <div class="xhs-col">
            <article class="xhs-card">
              <div class="xhs-card-media xhs-synth-ganhuo">
                <span class="xhs-synth-tag">干货复盘</span>
                <div class="xhs-synth-h">做 B2B 销售第三年，<mark>报价踩过的 3 个坑</mark></div>
                <div class="xhs-synth-list">① 上来就给底价<br>② 只报一个方案<br>③ 把采购当决策人</div>
              </div>
              <div class="xhs-card-body">
                <div class="xhs-card-title">报价不是结尾，是第二轮对话的开头</div>
                <div class="xhs-card-foot">
                  <div class="xhs-author"><span class="xhs-ava" style="background:#C2593F;">陈</span><span>陈默的销售笔记</span></div>
                  <span class="xhs-likes"><svg width="12" height="12" viewBox="0 0 16 16" fill="none"><path d="M8 13.7s-5.3-3.4-5.3-7.4A3.1 3.1 0 0 1 8 4.4a3.1 3.1 0 0 1 5.3 1.9c0 4-5.3 7.4-5.3 7.4z" stroke="#8C8C8C" stroke-width="1.3"/></svg>856</span>
                </div>
              </div>
            </article>
            <article class="xhs-card">
              <div class="xhs-card-media" style="aspect-ratio:4/3;"><img src="{_NEIGHBOR_ART_WATCH}" alt=""></div>
              <div class="xhs-card-body">
                <div class="xhs-card-title">拆解一块 1790 年怀表机芯的精密结构</div>
                <div class="xhs-card-foot">
                  <div class="xhs-author"><span class="xhs-ava" style="background:#264635;">物</span><span>器物志</span></div>
                  <span class="xhs-likes"><svg width="12" height="12" viewBox="0 0 16 16" fill="none"><path d="M8 13.7s-5.3-3.4-5.3-7.4A3.1 3.1 0 0 1 8 4.4a3.1 3.1 0 0 1 5.3 1.9c0 4-5.3 7.4-5.3 7.4z" stroke="#8C8C8C" stroke-width="1.3"/></svg>642</span>
                </div>
              </div>
            </article>
          </div>
        </div>
        <div class="xhs-tabbar"><span class="active">首页</span><span>热门</span><div class="xhs-plus-btn">+</div><span class="xhs-msg-wrap">消息<i class="xhs-red-dot"></i></span><span>我</span></div>
        <div class="home-indicator"></div>
      </div></div></div>
    </section>

    <!-- ② XIAOHONGSHU DETAIL -->
    <section class="screen-slot" id="screen-2">
      <div class="screen-caption"><strong>② 小红书「笔记详情页」</strong><span>3:4 大图 · 含右上角 1/6 角标</span></div>
      <div class="phone-outer"><div class="phone-bezel"><div class="phone-screen xhs-screen">
        <div class="dynamic-island"></div>
        {_ios_status_bar(False)}
        <div class="xhs-detail-nav">
          <div class="xhs-detail-author">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none"><path d="M15 5l-7 7 7 7" stroke="#222" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>
            <div class="xhs-detail-ava">{e(ava_char)}</div>
            <span class="xhs-detail-name">{e(author_name)}</span>
          </div>
          <div class="xhs-detail-right"><span class="xhs-follow-btn">关注</span><svg width="20" height="20" viewBox="0 0 20 20" fill="none"><path d="M13 3.5l4 4-4 4M17 7.5H9.5A4.5 4.5 0 0 0 5 12v4" stroke="#222" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
        </div>
        <div class="xhs-detail-hero"><img class="slot-xhs" src="{e(init_imgs['xhs_3x4'])}" alt="小红书详情主图"><div class="xhs-page-pill">1/6</div></div>
        <div class="xhs-dots"><i class="on"></i><i></i><i></i><i></i><i></i><i></i></div>
        <div class="xhs-detail-body">
          <div class="xhs-detail-h1 js-article-title">{e(display_title)}</div>
          <div class="xhs-detail-p">{e(body_excerpt)}</div>
          <div class="xhs-detail-tags">#深度阅读 #设计观察 #独立创作</div>
          <div class="xhs-detail-time">编辑于 刚刚</div>
        </div>
        <div class="xhs-detail-footer">
          <div class="xhs-comment-pill">说点什么...</div>
          <div class="xhs-act"><svg width="19" height="19" viewBox="0 0 20 20" fill="none"><path d="M10 17s-6.5-4.2-6.5-9A3.8 3.8 0 0 1 10 5.6 3.8 3.8 0 0 1 16.5 8c0 4.8-6.5 9-6.5 9z" stroke="#222" stroke-width="1.6"/></svg><span>684</span></div>
          <div class="xhs-act"><svg width="19" height="19" viewBox="0 0 20 20" fill="none"><path d="M10 3l2.1 4.4 4.9.7-3.5 3.4.8 4.8-4.3-2.3-4.3 2.3.8-4.8L3 8.1l4.9-.7L10 3z" stroke="#222" stroke-width="1.6" stroke-linejoin="round"/></svg><span>215</span></div>
          <div class="xhs-act"><svg width="19" height="19" viewBox="0 0 20 20" fill="none"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h7A2.5 2.5 0 0 1 16 5.5v6a2.5 2.5 0 0 1-2.5 2.5H9l-3.5 3v-3H6.5A2.5 2.5 0 0 1 4 11.5v-6z" stroke="#222" stroke-width="1.6" stroke-linejoin="round"/></svg><span>43</span></div>
        </div>
        <div class="home-indicator"></div>
      </div></div></div>
    </section>

    <!-- ③ WECHAT SUBSCRIPTION -->
    <section class="screen-slot" id="screen-3">
      <div class="screen-caption"><strong>③ 微信「订阅号」信息流</strong><span>2.35:1 + 1:1（推荐无字）</span></div>
      <div class="phone-outer"><div class="phone-bezel"><div class="phone-screen wx-screen">
        <div class="dynamic-island"></div>
        {_ios_status_bar(False)}
        <div class="wx-nav">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none"><path d="M15 5l-7 7 7 7" stroke="#111" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>
          <span class="wx-nav-title">订阅号消息</span>
          <div class="wx-nav-actions"><svg width="19" height="19" viewBox="0 0 20 20" fill="none"><circle cx="9" cy="9" r="5.5" stroke="#111" stroke-width="1.6"/><path d="M13.2 13.2L17 17" stroke="#111" stroke-width="1.6" stroke-linecap="round"/></svg><svg width="19" height="19" viewBox="0 0 20 20" fill="none"><circle cx="10" cy="7" r="3" stroke="#111" stroke-width="1.5"/><path d="M4.5 16.5c.8-2.6 2.9-4 5.5-4s4.7 1.4 5.5 4" stroke="#111" stroke-width="1.5" stroke-linecap="round"/></svg></div>
        </div>
        <div class="wx-feed-scroll">
          <div class="wx-frequent">
            <div class="wx-freq-head">常读的订阅号</div>
            <div class="wx-freq-row">
              <div class="wx-freq-item"><div class="wx-freq-ava ring" style="background:#1C272B;">{e(ava_char)}</div><span class="wx-freq-name">{e(oa_name)}</span></div>
              <div class="wx-freq-item"><div class="wx-freq-ava" style="background:#263238;">晚</div><span class="wx-freq-name">晚点LatePost</span></div>
              <div class="wx-freq-item"><div class="wx-freq-ava" style="background:#B53A2B;">少</div><span class="wx-freq-name">少数派</span></div>
              <div class="wx-freq-item"><div class="wx-freq-ava" style="background:#4A5D4E;">三</div><span class="wx-freq-name">三联生活周刊</span></div>
              <div class="wx-freq-item"><div class="wx-freq-ava" style="background:#3B4C66;">沉</div><span class="wx-freq-name">产品沉思录</span></div>
            </div>
          </div>
          <article class="wx-oa-card">
            <div class="wx-oa-head">
              <div class="wx-oa-left"><div class="wx-oa-ava" style="background:#1C272B;">{e(ava_char)}</div><span class="wx-oa-name">{e(oa_name)}</span><span class="wx-oa-time">刚刚</span></div>
              <span style="color:#999;font-weight:700;letter-spacing:1px;">···</span>
            </div>
            <div class="wx-oa-hero"><img class="slot-wx" src="{e(init_wx_src)}" alt="公众号 2.35:1 头图"></div>
            <div class="wx-oa-hero-title js-article-title">{e(display_title)}</div>
            <div class="wx-oa-subitem">
              <div class="wx-oa-sub-title">{e(subtitle or f"延伸笔记：{display_title}")}</div>
              <div class="wx-oa-sub-thumb"><img class="slot-sq" src="{e(init_sq_src)}" alt="次条 1:1 缩略图"></div>
            </div>
          </article>
          <article class="wx-oa-card">
            <div class="wx-oa-head">
              <div class="wx-oa-left"><div class="wx-oa-ava" style="background:#3B4C66;">沉</div><span class="wx-oa-name">产品沉思录</span><span class="wx-oa-time">昨天</span></div>
              <span style="color:#999;font-weight:700;letter-spacing:1px;">···</span>
            </div>
            <div class="wx-oa-hero"><img src="{_NEIGHBOR_ART_WX}" alt=""></div>
            <div class="wx-oa-hero-title">当工具不再追求“全能”，反而有了自己的审美轮廓</div>
          </article>
        </div>
        <div class="home-indicator"></div>
      </div></div></div>
    </section>

    <!-- ④ WECHAT CHAT SHARE -->
    <section class="screen-slot" id="screen-4">
      <div class="screen-caption"><strong>④ 微信「聊天窗口转发卡片」</strong><span>1:1 分享图 · 48×48px 缩略</span></div>
      <div class="phone-outer"><div class="phone-bezel"><div class="phone-screen wx-screen">
        <div class="dynamic-island"></div>
        {_ios_status_bar(False)}
        <div class="wx-chat-nav">
          <div class="wx-chat-back"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M15 5l-7 7 7 7" stroke="#111" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg><span class="wx-unread-pill">18</span></div>
          <span class="wx-nav-title">深度写作交流群 (24)</span>
          <span style="font-weight:700;letter-spacing:1.5px;color:#111;">···</span>
        </div>
        <div class="wx-chat-body">
          <div class="wx-time-stamp">18:42</div>
          <div class="wx-msg-row">
            <div class="wx-msg-ava" style="background:#465C6E;">林</div>
            <div class="wx-msg-col"><div class="wx-msg-sender">林远</div><div class="wx-bubble">刚看到这篇新文章，封面排版很克制，转给群里看看。</div></div>
          </div>
          <div class="wx-msg-row">
            <div class="wx-msg-ava" style="background:#465C6E;">林</div>
            <div class="wx-msg-col">
              <div class="wx-share-card">
                <div class="wx-share-title js-article-title">{e(display_title)}</div>
                <div class="wx-share-mid">
                  <div class="wx-share-desc">{e(body_excerpt)}</div>
                  <div class="wx-share-thumb"><img class="slot-sq" src="{e(init_sq_src)}" alt="微信 1:1 分享图"></div>
                </div>
                <div class="wx-share-foot"><span class="wx-oa-mini">公</span><span>公众号 · {e(oa_name)}</span></div>
              </div>
            </div>
          </div>
          <div class="wx-msg-row me">
            <div class="wx-msg-ava" style="background:#1C272B;">{e(ava_char)}</div>
            <div class="wx-msg-col"><div class="wx-bubble me">封面构图克制，微信里配着标题一起看不重字，一眼就想点进去</div></div>
          </div>
        </div>
        <div class="wx-composer">
          <svg width="26" height="26" viewBox="0 0 26 26" fill="none"><circle cx="13" cy="13" r="10.5" stroke="#222" stroke-width="1.5"/><path d="M11 10.2a4 4 0 0 1 0 5.6M8.5 12.2a1.5 1.5 0 0 1 0 1.6M13.5 8.2a6.8 6.8 0 0 1 0 9.6" stroke="#222" stroke-width="1.5" stroke-linecap="round"/></svg>
          <div class="wx-input-box"></div>
          <svg width="26" height="26" viewBox="0 0 26 26" fill="none"><circle cx="13" cy="13" r="10.5" stroke="#222" stroke-width="1.5"/><circle cx="9.8" cy="11" r="1.1" fill="#222"/><circle cx="16.2" cy="11" r="1.1" fill="#222"/><path d="M9.2 15.2c1 1.6 2.3 2.3 3.8 2.3s2.8-.7 3.8-2.3" stroke="#222" stroke-width="1.5" stroke-linecap="round"/></svg>
          <svg width="26" height="26" viewBox="0 0 26 26" fill="none"><circle cx="13" cy="13" r="10.5" stroke="#222" stroke-width="1.5"/><path d="M13 8.5v9M8.5 13h9" stroke="#222" stroke-width="1.6" stroke-linecap="round"/></svg>
        </div>
        <div class="home-indicator"></div>
      </div></div></div>
    </section>

    <!-- ⑤ WECHAT MOMENTS -->
    <section class="screen-slot" id="screen-5">
      <div class="screen-caption"><strong>⑤ 微信「朋友圈转发链接条」</strong><span>1:1 分享图 · 44×44px 缩略</span></div>
      <div class="phone-outer"><div class="phone-bezel"><div class="phone-screen wx-moments-screen">
        <div class="dynamic-island"></div>
        <div class="wx-moments-hero">
          <img class="wx-moments-hero-bg" src="{_NEIGHBOR_ART_WX}" alt="">
          {_ios_status_bar(True)}
          <div class="wx-moments-nav">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none"><path d="M15 5l-7 7 7 7" stroke="#FFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none"><path d="M4 7.5A2 2 0 0 1 6 5.5h2l1.3-1.8h5.4L16 5.5h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-9z" stroke="#FFF" stroke-width="1.7"/><circle cx="12" cy="12" r="3" stroke="#FFF" stroke-width="1.7"/></svg>
          </div>
          <div class="wx-moments-me"><span class="wx-moments-me-name">{e(author_name)}</span><div class="wx-moments-me-ava">{e(ava_char)}</div></div>
        </div>
        <div class="wx-moments-list">
          <article class="wx-moment-item">
            <div class="wx-moment-ava" style="background:#465C6E;">林</div>
            <div class="wx-moment-content">
              <div class="wx-moment-nick">林远</div>
              <div class="wx-moment-text">刚看完，观点和封面拼贴一样干净利落。</div>
              <div class="wx-moment-link">
                <div class="wx-moment-thumb"><img class="slot-sq" src="{e(init_sq_src)}" alt="朋友圈 1:1 缩略图"></div>
                <div class="wx-moment-link-title js-article-title">{e(display_title)}</div>
              </div>
              <div class="wx-moment-meta"><span class="wx-moment-time">15分钟前</span><span class="wx-moment-act">··</span></div>
              <div class="wx-moment-likes">♡ {e(author_name)}, 苏晚, 产品老周</div>
            </div>
          </article>
          <article class="wx-moment-item" style="border-bottom:none;">
            <div class="wx-moment-ava" style="background:#6E5748;">苏</div>
            <div class="wx-moment-content">
              <div class="wx-moment-nick">苏晚</div>
              <div class="wx-moment-text">周末逛展拍到的机械结构，和复古拼贴质感意外很搭。</div>
              <div class="wx-moment-photo"><img src="{_NEIGHBOR_ART_WATCH}" alt=""></div>
              <div class="wx-moment-meta"><span class="wx-moment-time">1小时前</span><span class="wx-moment-act">··</span></div>
            </div>
          </article>
        </div>
        <div class="home-indicator"></div>
      </div></div></div>
    </section>
  </div>
</main>

<script>
  const FILES = {json.dumps(files, ensure_ascii=False)};
  const CLEAN_FILES = {json.dumps(clean_files, ensure_ascii=False)};
  const CG = {json.dumps(cg, ensure_ascii=False)};
  const STATUS_LABELS = {json.dumps(_STATUS_TEXT, ensure_ascii=False)};
  let activeTpl = {json.dumps(active_tpl)};
  let wxMode = {json.dumps(init_wx_mode)};

  function applyWeChatMedia() {{
    const imgs = FILES[activeTpl];
    if (!imgs) return;
    const useClean = wxMode === "clean" && CLEAN_FILES.wechat_235x1 && CLEAN_FILES.share_1x1;
    const wxSrc = useClean ? CLEAN_FILES.wechat_235x1 : imgs.wechat_235x1;
    const sqSrc = useClean ? CLEAN_FILES.share_1x1 : imgs.share_1x1;
    document.querySelectorAll(".slot-wx").forEach(el => {{ el.src = wxSrc; }});
    document.querySelectorAll(".slot-sq").forEach(el => {{ el.src = sqSrc; }});
    document.querySelectorAll("[data-wx-mode]").forEach(b => b.classList.toggle("active", b.dataset.wxMode === wxMode));
  }}

  function switchWxMode(mode) {{
    if (mode !== "clean" && mode !== "text") return;
    wxMode = mode;
    applyWeChatMedia();
  }}

  function switchTpl(tpl) {{
    if (!FILES[tpl]) return;
    activeTpl = tpl;
    const imgs = FILES[tpl];
    document.querySelectorAll(".slot-xhs").forEach(el => {{ el.src = imgs.xhs_3x4; }});
    applyWeChatMedia();
    document.querySelectorAll("[data-tpl]").forEach(b => b.classList.toggle("active", b.dataset.tpl === tpl));

    const info = CG[tpl];
    if (info) {{
      const st = info.status || "pass";
      const cgBar = document.getElementById("cg-bar");
      const cgBadge = document.getElementById("cg-badge");
      cgBar.className = "cg-bar " + st;
      cgBadge.className = "cg-badge " + st;
      cgBadge.textContent = STATUS_LABELS[st] || st;
      document.getElementById("cg-reason").textContent = info.reason_zh || "";
      const m = info.metrics || {{}};
      document.getElementById("cg-metrics").innerHTML =
        `<span>P90饱和度: ${{m.p90_sat}}</span>` +
        `<span>P90彩度: ${{m.p90_chroma ?? "-"}}</span>` +
        `<span>缤纷占比: ${{Math.round((m.vibrant_share || 0) * 100)}}%</span>` +
        `<span>平均亮度: ${{m.mean_lum}}</span>` +
        `<span>黄调冲突: ${{Math.round((m.yellow_conflict || 0) * 100)}}%</span>`;
    }}
  }}

  document.querySelectorAll("[data-tpl]").forEach(btn => {{
    btn.addEventListener("click", () => switchTpl(btn.dataset.tpl));
  }});

  document.querySelectorAll("[data-wx-mode]").forEach(btn => {{
    btn.addEventListener("click", () => switchWxMode(btn.dataset.wxMode));
  }});

  document.querySelectorAll("[data-scale]").forEach(btn => {{
    btn.addEventListener("click", () => {{
      document.querySelectorAll("[data-scale]").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      document.documentElement.style.setProperty("--phone-scale", btn.dataset.scale);
    }});
  }});

  const titleInput = document.getElementById("title-input");
  titleInput.addEventListener("input", () => {{
    const val = titleInput.value.trim() || {json.dumps(display_title, ensure_ascii=False)};
    document.querySelectorAll(".js-article-title").forEach(el => {{ el.textContent = val; }});
  }});

  const params = new URLSearchParams(window.location.search);
  const qTpl = params.get("tpl");
  const qWx = params.get("wx");
  if (qWx === "text" || qWx === "clean") wxMode = qWx;
  if (qTpl && FILES[qTpl]) switchTpl(qTpl);
  else applyWeChatMedia();
</script>
</body>
</html>
"""
    out_path.write_text(page, encoding="utf-8")
    return out_path
