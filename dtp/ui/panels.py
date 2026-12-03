"""Панелі головного екрана: контекст зміни, статистика, список плану, діаграма, таблиця."""
from __future__ import annotations

from datetime import datetime
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ..planning import LEVELS, PlanResult
from ..providers.base import AlertStatus, WeatherResult
from .theme import LEVEL_COLORS, fmt_mu, fmt_p, fmt_rr, station_svg, uk

SOURCE_LABEL = {"live": "оновлено щойно", "cache": "із кешу", "unavailable": "недоступно"}


def _item(icon: str, title: str, value: str, detail: str = "", tone: str = "") -> str:
    return (
        f'<div class="chip"><div class="ic {tone}"><span class="ms">{icon}</span></div>'
        f'<div><div class="t">{escape(title)}</div><div class="v">{value}</div>'
        f'{f"<div class=d>{escape(detail)}</div>" if detail else ""}</div></div>'
    )


def render_context(
    weather: WeatherResult,
    alert: AlertStatus,
    notify_text: str,
    notify_kind: str,
) -> None:
    if weather.ok:
        s = weather.summary
        w = _item(
            "partly_cloudy_day",
            "Погода на зміну",
            f"{escape(str(s['conditions']))}, {s['temp_mean']:.0f} °C (від {s['temp_min']:.0f} до {s['temp_max']:.0f})",
            # f"Опади {uk(s['precip_sum'])} мм, вітер до {s['wind_max']:.0f} км/год. {weather.message}",
            f"Опади {uk(s['precip_sum'])} мм, вітер до {s['wind_max']:.0f} км/год. 28.11.2026",
        )
    else:
        w = _item("cloud_off", "Погода на зміну", "Дані недоступні", weather.message or "Visual Crossing не відповідає", "warn")
    if alert.active is None:
        a = _item("notifications_paused", "Повітряна тривога", "Не враховується", alert.message)
    else:
        a = _item(
            "notifications_active",
            "Повітряна тривога",
            "Триває" if alert.active else "Немає",
            alert.message,
            "bad" if alert.active else "ok",
        )
    tone = {"sent": "ok", "duplicate": "", "none": ""}.get(notify_kind, "")
    icon = {"sent": "mark_email_read", "duplicate": "history", "none": "mail_lock"}.get(notify_kind, "mail")
    n = _item(icon, "Сповіщення", escape(notify_text), "", tone)
    st.markdown(f'<div class="chips">{w}{a}{n}</div>', unsafe_allow_html=True)


def render_stats(plan: PlanResult) -> None:
    s = plan.summary
    st.markdown(
        f'<div class="verdict">План із <b>{s["k"]}</b> ділянок охоплює <b>{uk(s["coverage_share"] * 100)} %</b> '
        f'очікуваних ДТП міста, у <b>{uk(s["expected_uplift"])}</b> раза краще за випадковий вибір.</div>'
        f'<div class="facts">'
        f'<div><b>{uk(s["expected_city"], 3)}</b>очікувано ДТП у місті за зміну</div>'
        f'<div><b>{uk(s["expected_plan"], 3)}</b>очікувано ДТП у плані</div>'
        f'<div><b>{uk(s["rr_max"])}×</b>найвищий відносний ризик ділянки</div>'
        f'<div><b>{s["n_cells"]}</b>ділянок міста по 500×500&nbsp;м</div></div>',
        unsafe_allow_html=True,
    )


def render_plan_list(plan: PlanResult) -> None:
    """Схема маршруту: комірки плану як станції лінії, колір відрізка = рівень наступної станції."""
    pc = plan.plan_cells
    n = len(pc)
    stops = []
    for i, r in enumerate(pc.itertuples()):
        color = LEVEL_COLORS[r.level]
        pos = "only" if n == 1 else "first" if i == 0 else "last" if i == n - 1 else ""
        stops.append(
            f'<a class="stop {pos}" style="--seg:{color}" href="{escape(r.map_url)}" target="_blank" rel="noopener" '
            f'title="Відкрити координати ділянки">'
            f'{station_svg(r.level, int(r.rank), 44)}'
            f'<div><div class="name">Ділянка {int(r.cell_id)}</div>'
            f'<div class="sub">{escape(str(r.district))}, <i style="color:{color}">{r.level.lower()}</i></div></div>'
            f'<div class="nums"><b>{uk(r.rr)}×</b>μ {uk(r.mu_shift, 5)}<br>шанс {uk(r.p * 100, 2)} %</div></a>'
        )
    st.markdown(f'<div class="route">{"".join(stops)}</div>', unsafe_allow_html=True)


def render_level_chart(plan: PlanResult) -> None:
    counts = plan.summary["level_counts"]
    fig = go.Figure(
        go.Bar(
            x=LEVELS,
            y=[counts[lv] for lv in LEVELS],
            marker_color=[LEVEL_COLORS[lv] for lv in LEVELS],
            text=[counts[lv] for lv in LEVELS],
            textposition="outside",
            hovertemplate="%{x}: %{y} ділянок<extra></extra>",
        )
    )
    fig.update_layout(
        title=dict(text="Ділянки за рівнем ризику", font=dict(family="IBM Plex Sans, Arial, sans-serif", size=20)),
        height=340,
        margin=dict(l=10, r=10, t=50, b=10),
        yaxis_title="ділянок",
        showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="IBM Plex Sans, Arial, sans-serif", color="#1e2a33", size=14),
        yaxis=dict(gridcolor="rgba(30,42,51,.12)", zeroline=False),
    )
    st.plotly_chart(fig, width="stretch")


def cells_export(plan: PlanResult) -> pd.DataFrame:
    df = plan.cells[
        ["rank", "cell_id", "level", "mu_shift", "mu_t1", "mu_t2", "rr", "p", "district", "lat", "lon", "in_plan", "map_url"]
    ].copy()
    df.insert(0, "date", plan.date.isoformat())
    df.insert(1, "shift", plan.shift)
    return df


def render_cells_table(plan: PlanResult) -> None:
    df = cells_export(plan)
    st.dataframe(
        df,
        hide_index=True,
        height=420,
        width="stretch",
        column_config={
            "date": st.column_config.TextColumn("Дата"),
            "shift": st.column_config.NumberColumn("Зміна", help="0 — 00–06, 1 — 06–12, 2 — 12–18, 3 — 18–24"),
            "rank": st.column_config.NumberColumn("Ранг"),
            "cell_id": st.column_config.NumberColumn("Ділянка"),
            "level": st.column_config.TextColumn("Рівень"),
            "mu_shift": st.column_config.NumberColumn("μ за зміну", format="%.5f"),
            "mu_t1": st.column_config.NumberColumn("μ, 1-й інтервал", format="%.5f"),
            "mu_t2": st.column_config.NumberColumn("μ, 2-й інтервал", format="%.5f"),
            "rr": st.column_config.NumberColumn("RR", format="%.2f"),
            "p": st.column_config.NumberColumn("P(≥1 ДТП)", format="%.4f"),
            "district": st.column_config.TextColumn("Район"),
            "lat": st.column_config.NumberColumn("Широта", format="%.5f"),
            "lon": st.column_config.NumberColumn("Довгота", format="%.5f"),
            "in_plan": st.column_config.CheckboxColumn("У плані"),
            "map_url": st.column_config.LinkColumn("Координати", display_text="Відкрити"),
        },
    )


def format_dt(iso) -> str:
    if not isinstance(iso, str) or not iso:
        return "—"
    return datetime.fromisoformat(iso).strftime("%d.%m.%Y %H:%M")
