"""Візуальна мова інтерфейсу: схема міського маршруту.

План патрулювання — це лінія зі станціями (комірки в порядку пріоритету), доба — лінія
з чотирма зупинками (зміни). Колір станції = рівень ризику, розмір і заповнення дублюють його.
"""
from __future__ import annotations

import math
from html import escape

import streamlit as st

from ..planning import LEVEL_CRITICAL, LEVEL_HIGH, LEVEL_LOW, LEVEL_MEDIUM

VIOLET = "#0a5c8f"
VIOLET_DEEP = "#34414d"
LILAC = "#fbfbf6"
INK = "#1e2a33"
MUTED = "#5d6a73"

LEVEL_COLORS = {
    LEVEL_CRITICAL: "#c4202e",
    LEVEL_HIGH: "#e3a008",
    LEVEL_MEDIUM: "#2f78b7",
    LEVEL_LOW: "#86939c",
}

# Відносний ризик RR: від кольору підложки до винного
RR_BINS: list[tuple[float, str, str]] = [
    (0.5, "#dfe3df", "менше 0,5"),
    (1.0, "#f6e38a", "0,5–1"),
    (2.0, "#f2bf4a", "1–2"),
    (4.0, "#ea8a3a", "2–4"),
    (8.0, "#d1432f", "4–8"),
    (math.inf, "#7a1430", "8 і більше"),
]

# Втрата швидкості (TomTom): синя шкала, щоб не плутати з RR
TRAFFIC_BINS: list[tuple[float, str, str]] = [
    (0.10, "#e4eef2", "до 10 %"),
    (0.25, "#b7d4e2", "10–25 %"),
    (0.40, "#7fb0cc", "25–40 %"),
    (0.60, "#3f84ae", "40–60 %"),
    (math.inf, "#1b4a7a", "понад 60 %"),
]


def traffic_color(v: float) -> str:
    for upper, color, _ in TRAFFIC_BINS:
        if v < upper:
            return color
    return TRAFFIC_BINS[-1][1]


def rr_color(rr: float) -> str:
    for upper, color, _ in RR_BINS:
        if rr < upper:
            return color
    return RR_BINS[-1][1]


def fmt_mu(mu: float) -> str:
    return f"{mu:.5f}"


def fmt_p(p: float) -> str:
    return f"{p * 100:.2f}%"


def fmt_rr(rr: float) -> str:
    return f"{rr:.2f}×"


def uk(x: float, digits: int = 1) -> str:
    """Число з десятковою комою."""
    return f"{x:.{digits}f}".replace(".", ",")


# --- станції ---------------------------------------------------------------------------
def station_svg(level: str, label: str | int = "", size: int = 40) -> str:
    """Станція рівня ризику. Критична — суцільна, висока — подвійне кільце, середня — кільце, низька — мала."""
    color = LEVEL_COLORS[level]
    text = str(label)
    fs = 38 if len(text) == 1 else 31 if len(text) == 2 else 24
    if level == LEVEL_CRITICAL:
        shape = f'<circle cx="50" cy="50" r="46" fill="{color}"/><circle cx="50" cy="50" r="46" fill="none" stroke="#fff" stroke-width="5"/>'
        fill = "#fff"
    elif level == LEVEL_HIGH:
        shape = (
            f'<circle cx="50" cy="50" r="46" fill="#fff" stroke="{color}" stroke-width="9"/>'
            f'<circle cx="50" cy="50" r="31" fill="{color}" fill-opacity=".16"/>'
        )
        fill = INK
    elif level == LEVEL_MEDIUM:
        shape = f'<circle cx="50" cy="50" r="42" fill="#fff" stroke="{color}" stroke-width="9"/>'
        fill = INK
    else:
        shape = f'<circle cx="50" cy="50" r="36" fill="#fff" stroke="{color}" stroke-width="8"/>'
        fill = INK
    body = (
        f'<text x="50" y="{50 + fs * 0.36:.1f}" text-anchor="middle" font-family="IBM Plex Sans, Arial, sans-serif" '
        f'font-weight="700" font-size="{fs}" fill="{fill}">{escape(text)}</text>'
        if text
        else ""
    )
    return f'<svg class="stn" width="{size}" height="{size}" viewBox="0 0 100 100" role="img" aria-label="{escape(level)} {escape(text)}">{shape}{body}</svg>'


# --- логотип ---------------------------------------------------------------------------
def _mark_paths(outline: bool = False) -> str:
    """Знак: комірка 500 м із сіткою, маршрут патрулювання та станція призначення."""
    if outline:
        base = '<rect x="1.5" y="1.5" width="85" height="85" rx="15" fill="#34414d" stroke="#fff" stroke-opacity=".55" stroke-width="3"/>'
    else:
        base = '<rect x="0" y="0" width="88" height="88" rx="16" fill="#34414d"/>'
    return (
        base
        + '<path d="M29.3 6V82M58.7 6V82M6 29.3H82M6 58.7H82" stroke="#fff" stroke-opacity=".16" stroke-width="2"/>'
        + '<path d="M15 73H34V51H60V27" fill="none" stroke="#f2c230" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
        + '<circle cx="15" cy="73" r="4.5" fill="#fff"/>'
        + '<circle cx="60" cy="25" r="11" fill="#c4202e" stroke="#fff" stroke-width="4"/>'
    )


def logo_mark_svg(size: int = 36, outline: bool = False) -> str:
    return f'<svg width="{size}" height="{size}" viewBox="0 0 88 88" role="img" aria-label="Логотип">{_mark_paths(outline)}</svg>'


def logo_svg() -> str:
    """Повний логотип: знак і напис."""
    return (
        '<svg viewBox="0 0 470 96" role="img" aria-label="Моніторинг ДТП, Львів">'
        f'<g transform="translate(0 4)">{_mark_paths()}</g>'
        '<text x="108" y="50" font-family="IBM Plex Sans, Arial, sans-serif" font-weight="700" font-size="40" fill="#34414d" letter-spacing="-.4">Моніторинг ДТП</text>'
        '<rect x="109" y="62" width="34" height="5" fill="#f2c230"/>'
        '<text x="109" y="88" font-family="IBM Plex Sans, Arial, sans-serif" font-weight="400" font-size="19" fill="#5d6a73">Львів, превентивне реагування</text>'
        '</svg>'
    )


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');

:root {
  --violet:#0a5c8f; --violet-deep:#34414d; --lilac:#fbfbf6; --lilac-2:#c3cac6; --ink:#1e2a33; --muted:#5d6a73;
  --red:#c4202e; --orange:#e3a008; --amber:#f2c230; --concrete:#e5e8e6; --asphalt:#34414d; --blue:#0a5c8f; --yellow:#f2c230;
  --font:'IBM Plex Sans','Segoe UI',Arial,Helvetica,sans-serif;
}
html, body, .stApp, .stMarkdown, p, label, input, textarea, button, h1, h2, h3, h4, [data-baseweb] {font-family: var(--font);}
[data-testid="stIconMaterial"], .ms {font-family: "Material Symbols Rounded" !important; font-weight: 400;
  letter-spacing: normal; text-transform: none; font-feature-settings: "liga"; -webkit-font-feature-settings: "liga";}
.ms {font-size: 20px; line-height: 1; display: inline-block; vertical-align: middle; user-select: none;}
.stApp {background: var(--concrete);}
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding-top: 1.1rem; padding-bottom: 3rem; max-width: 1580px;}
h1, h2, h3, h4 {color: var(--ink); letter-spacing: 0; font-weight: 600 !important;}
h3 {font-size: 1.55rem !important;}
*:focus-visible {outline: 3px solid var(--orange) !important; outline-offset: 2px;}

/* ---------- шапка: назва та лінія змін ---------- */
.head {display:grid; grid-template-columns: minmax(0, 1.25fr) minmax(360px, 1fr); gap: 20px 48px; align-items:center;
       padding: 6px 0 22px; border-bottom: 6px solid var(--asphalt);}
.head h1 {margin: 0 !important; padding: 0 !important; line-height: 0 !important;}
.head > div:first-child {display:flex; flex-direction: column; justify-content: center;}
.head h1 svg {display:block; height: clamp(64px, 6.2vw, 92px); width: auto;}
.vh {position:absolute; width:1px; height:1px; overflow:hidden; clip: rect(0 0 0 0); white-space: nowrap;}
.head .lead {font: 400 16px/1.4 var(--font); color: var(--muted); margin-top: 14px !important; max-width: 52ch;}
.line {position: relative;}
.line .meta {display:flex; justify-content: space-between; align-items: baseline; margin-bottom: 4px; gap: 12px;}
.line .meta b {font: 700 24px var(--font); color: var(--ink);}
.line .meta span {font: 500 15px var(--font); color: var(--muted);}
.line .meta.src {margin-top: 12px;}
.line svg {display:block; width: 100%; height: auto; overflow: visible;}
.line .track {stroke-dasharray: 600; stroke-dashoffset: 600; animation: lay 1.1s cubic-bezier(.3,.7,.2,1) .15s forwards;}
@keyframes lay {to {stroke-dashoffset: 0;}}
@media (prefers-reduced-motion: reduce) {.line .track {animation: none; stroke-dashoffset: 0;}}
@media (max-width: 900px) {.head {grid-template-columns: 1fr;}}

/* ---------- вкладки ---------- */
[role="tablist"] {gap: 4px; border-bottom: 2px solid var(--lilac-2); margin-top: 6px;}
[role="tab"] {background: transparent; padding: 12px 20px; border-radius: 14px 14px 0 0; cursor: pointer;}
[role="tab"] p {font: 500 16px var(--font) !important; color: var(--muted);}
[role="tab"][aria-selected="true"] p {color: var(--violet-deep) !important;}
[role="tab"][aria-selected="true"] {background: var(--lilac);}
.react-aria-SelectionIndicator {background-color: var(--violet) !important; height: 5px !important; border-radius: 3px 3px 0 0;}

/* ---------- рядок чипів: погода, тривога, сповіщення ---------- */
.chips {display:flex; flex-wrap: wrap; gap: 12px; margin: 18px 0 4px;}
.chip {display:flex; align-items:center; gap: 12px; background: var(--lilac); border-radius: 26px; padding: 9px 22px 9px 10px; min-width: 0; flex: 1 1 300px;}
.chip .ic {flex: 0 0 auto; width: 40px; height: 40px; border-radius: 50%; display:flex; align-items:center; justify-content:center;
           background: var(--violet); color: #fff;}
.chip .ic.warn {background: var(--amber); color: var(--ink);}
.chip .ic.ok {background: #1b9e5c;}
.chip .ic.bad {background: var(--red);}
.chip .t {font: 600 16px/1.2 var(--font); color: var(--ink);}
.chip .v {font: 400 14.5px/1.3 var(--font); color: var(--ink);}
.chip .d {font: 400 13px/1.3 var(--font); color: var(--muted);}

/* ---------- підсумок ---------- */
.verdict {font: 500 clamp(22px, 2.1vw, 31px)/1.25 var(--font); letter-spacing: 0; color: var(--ink); max-width: 40ch; margin: 24px 0 12px;}
.verdict b {color: var(--violet); font-weight: 700;}
.facts {display:flex; flex-wrap: wrap; gap: 6px 28px; margin: 0 0 20px;}
.facts div {font: 400 15px var(--font); color: var(--muted);}
.facts b {font: 600 21px var(--font); color: var(--violet-deep); margin-right: 7px;}

/* ---------- схема маршруту ---------- */
.panel-h {font: 600 21px var(--font); color: var(--ink); margin: 0 0 2px;}
.panel-s {font: 400 14.5px var(--font); color: var(--muted); margin: 0 0 10px;}
.route {max-height: 640px; overflow-y: auto; padding: 8px 6px 8px 0;}
.stop {position: relative; display:grid; grid-template-columns: 48px minmax(0,1fr) auto; gap: 14px; align-items:center;
       text-decoration: none; color: var(--ink); padding: 10px 6px 10px 0; min-height: 64px; border-radius: 12px;}
.stop::before {content:""; position:absolute; left: 20px; width: 8px; top: 0; bottom: 0; background: var(--seg); z-index: 0;}
.stop.first::before {top: 50%;}
.stop.last::before {bottom: 50%;}
.stop.only::before {display:none;}
.stop .stn {position: relative; z-index: 1; justify-self: center;}
.route a.stop, .route a.stop:hover {color: var(--ink) !important; text-decoration: none !important;}
.stop:hover {background: var(--lilac);}
.stop .name {font: 700 18px/1.15 var(--font); color: var(--ink);}
.stop .sub {font: 500 14px var(--font); color: var(--muted);}
.stop .sub i {font-style: normal; font-weight: 700;}
.stop .nums {text-align: right; font: 500 14px/1.25 var(--font); color: var(--muted); font-variant-numeric: tabular-nums;}
.stop .nums b {display:block; font: 700 22px var(--font); color: var(--ink);}

/* ---------- метрики, контейнери, кнопки ---------- */
[data-testid="stMetric"] {background: var(--lilac); border-radius: 20px; padding: 14px 20px;}
[data-testid="stMetricLabel"] p {font: 500 15px var(--font) !important; color: var(--muted);}
[data-testid="stMetricValue"] {font-family: var(--font) !important; font-weight: 700; font-size: 2.2rem; color: var(--violet-deep);}
div[data-testid="stVerticalBlock"] > div > div[data-testid="stVerticalBlockBorderWrapper"] {
  border-radius: 20px !important; border: 2px solid var(--lilac-2) !important; background: var(--lilac);}
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
  border-radius: 999px; font: 600 16px var(--font); padding: .5rem 1.4rem; border: 2px solid var(--violet);}
.stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] > button[kind="primary"] {background: var(--violet); color: #fff;}
[data-testid="stDataFrame"] {border-radius: 16px; overflow: hidden; border: 2px solid var(--lilac-2);}
[data-testid="stAlert"] {border-radius: 18px;}
[data-baseweb="input"], [data-baseweb="select"] > div {border-radius: 14px !important;}
.muted {color: var(--muted); font-size: 14px;}

/* ---------- сайдбар ---------- */
[data-testid="stSidebar"] {border-right: 6px solid var(--yellow);}
[data-testid="stSidebar"] [role="radiogroup"] {gap: 1.1rem; padding-top: .35rem;}
[data-testid="stSidebar"] [role="radiogroup"] label {padding: .2rem 0;}
[data-testid="stSidebar"] h1 {font: 700 1.6rem var(--font) !important; color: #fff;}
[data-testid="stSidebar"] label p {font: 500 15px var(--font) !important; color: #d3dde3;}
.sb-brand {display:flex; align-items:center; gap: 12px; margin-bottom: 8px;}
.sb-brand span {font: 600 16px var(--font); color: #d3dde3;}
.sb-clock {margin: 10px 0 18px; padding: 14px 18px; border-radius: 22px; background: #2b3641;}
.sb-clock .t {font: 600 38px/1 var(--font); color: #fff; font-variant-numeric: tabular-nums;}
.sb-clock .d {font: 400 14.5px var(--font); color: #d3dde3; margin-top: 4px;}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def badge(level: str) -> str:
    return f'<span style="display:inline-block;padding:1px 10px;border-radius:999px;color:#fff;font:600 12px IBM Plex Sans,Arial,sans-serif;background:{LEVEL_COLORS[level]}">{level}</span>'


def day_line(shift: int) -> str:
    """Доба як лінія з чотирма зупинками. Активна зміна — велика станція."""
    w, h, pad = 560, 74, 40
    xs = [pad + i * (w - 2 * pad) / 3 for i in range(4)]
    y = 26
    parts = [f'<line class="track" x1="{xs[0]}" y1="{y}" x2="{xs[-1]}" y2="{y}" stroke="#0a5c8f" stroke-width="9" stroke-linecap="round"/>']
    for i, x in enumerate(xs):
        label = f"{i * 6:02d}–{(i + 1) * 6:02d}"
        if i == shift:
            parts.append(
                f'<circle cx="{x}" cy="{y}" r="21" fill="#fbfbf6" stroke="#0a5c8f" stroke-width="9"/>'
                f'<circle cx="{x}" cy="{y}" r="8" fill="#f2c230"/>'
                f'<text x="{x}" y="{y + 50}" text-anchor="middle" font-family="IBM Plex Sans, Arial, sans-serif" font-weight="600" font-size="18" fill="#1e2a33">{label}</text>'
            )
        else:
            parts.append(
                f'<circle cx="{x}" cy="{y}" r="11" fill="#fff" stroke="#0a5c8f" stroke-width="6"/>'
                f'<text x="{x}" y="{y + 46}" text-anchor="middle" font-family="IBM Plex Sans, Arial, sans-serif" font-weight="500" font-size="16" fill="#5d6a73">{label}</text>'
            )
    return f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Зміни доби, активна {shift * 6:02d}–{(shift + 1) * 6:02d}">{"".join(parts)}</svg>'


def masthead(date_text: str, shift: int, interval: str, k: int, mode_name: str, source: str | None) -> None:
    src = f"Прогноз: {escape(source)}" if source else ""
    st.markdown(
        f"""
<div class="head">
  <div>
    <h1>{logo_svg()}<span class="vh">Система моніторингу та превентивного реагування на ДТП</span></h1>
  </div>
  <div class="line">
    <div class="meta"><b>{date_text}</b><span>{escape(mode_name)}, k = {k}</span></div>
    {day_line(shift)}
    <div class="meta src"><span>{src}</span></div>
  </div>
</div>
""",
        unsafe_allow_html=True,
    )
