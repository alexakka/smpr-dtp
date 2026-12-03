"""Система моніторингу та превентивного реагування на ДТП у місті Львові.

Запуск: streamlit run app.py
"""
from __future__ import annotations

import streamlit as st

from dtp import repo
from dtp.config import shift_label
from dtp.forecast.base import ForecastUnavailable
from dtp.service import DispatchService
from dtp.ui import tabs
from dtp.ui.mapview import build_map
from dtp.ui.panels import (
    cells_export,
    render_cells_table,
    render_context,
    render_level_chart,
    render_plan_list,
    render_stats,
)
from dtp.ui.sidebar import render_sidebar
from dtp.providers.base import AlertStatus
from dtp.ui.theme import inject_css, masthead
from streamlit_folium import st_folium

from pathlib import Path

from PIL import Image

st.set_page_config(
    page_title="Моніторинг ДТП, Львів",
    page_icon=Image.open(Path(__file__).parent / "dtp" / "ui" / "assets" / "icon.png"),
    layout="wide",
)
inject_css()


@st.cache_resource
def get_service() -> DispatchService:
    svc = DispatchService()
    svc.prepare_history()
    return svc


@st.cache_data(ttl=600, show_spinner=False)
def cached_weather(d_iso: str, shift: int):
    from datetime import date

    return get_service().shift_weather(date.fromisoformat(d_iso), shift)


@st.cache_data(show_spinner=False)
def geometry_by_cell() -> dict[int, str]:
    cells = get_service().cells()
    return dict(zip(cells["cell_id"].astype(int), cells["geometry_wkt"]))


service = get_service()
state = render_sidebar(service)

# --- Розрахунок плану ---------------------------------------------------------------
plan = None
plan_id: int | None = None
notify_kind, notify_text = "info", ""
error: str | None = None

try:
    plan = service.compute_plan(state.date, state.shift, state.k)
    if state.mode == "auto":
        key = (state.date, state.shift, service.csv_provider.version)
        if st.session_state.get("job_key") != key:
            # Ідемпотентний «наздоганяючий» запуск: те саме, що робить планувальник на початку зміни
            st.session_state["job"] = service.run_shift_job(when=service.now())
            st.session_state["job_key"] = key
        job = st.session_state["job"]
        plan_id = job.plan_id
        from dtp import db

        with db.session(service.cfg.db_path) as conn:
            info = repo.plan_notification_summary(conn, plan_id)
        total = sum(info["by_recipient"].values())
        parts = ", ".join(
            f"{ {'patrol': 'патруль', 'ambulance': 'швидка'}[k] } — {v}" for k, v in info["by_recipient"].items()
        )
        when = info["at"][11:16] if info["at"] else ""
        if job.dispatch.status == "sent":
            notify_kind, notify_text = "sent", f"Надіслано {total} повідомлень ({parts}) о {when}"
        else:
            notify_kind, notify_text = "duplicate", f"Повідомлення для цього плану вже надсилалися ({total}, {parts}); дублікат пропущено"
    else:
        key = (state.date, state.shift, state.k, service.csv_provider.version)
        if st.session_state.get("manual_saved") != key:
            service.save_manual_plan(plan)
            st.session_state["manual_saved"] = key
        notify_kind, notify_text = "none", "У режимі «Вибір зміни» повідомлення не надсилаються"
except ForecastUnavailable as exc:
    error = f"Прогноз на {state.date.strftime('%d.%m.%Y')} недоступний: {exc}."
except Exception as exc:  # показуємо помилку, а не падаємо
    error = f"Не вдалося побудувати план: {exc}"

# --- Заголовок зміни -----------------------------------------------------------------
mode_name = "Поточна зміна" if state.mode == "auto" else "Вибір зміни"
masthead(
    state.date.strftime("%d.%m.%Y"), state.shift, shift_label(state.shift), state.k, mode_name, plan.source if plan else None
)

if state.mode == "auto" and plan is not None and state.k != service.cfg.default_k:
    st.caption("Показано вибір для іншого k; повідомлення сформовано для плану за замовчуванням.")

if state.applied and plan is not None:
    st.toast("Прогноз оновлено", icon=":material/check_circle:")

if error:
    st.error(error, icon=":material/warning:")

main_tab, notif_tab, hist_tab, quality_tab, services_tab = st.tabs(
    ["Карта й план", "Сповіщення", "Історія планів", "Якість прогнозу", "Дані та сервіси"]
)

with main_tab:
    if plan is None:
        st.warning(
            "Немає прогнозу для обраної зміни. Оберіть іншу дату в режимі «Вибір зміни»."
        )
    else:
        if state.mode == "auto":
            alert_info = service.alert_status()
        else:
            alert_info = AlertStatus(
                None, "alerts", f"{service.alerts.shift_summary(plan.date, plan.shift)}. У цьому режимі статус тривоги не використовується"
            )
        render_context(cached_weather(plan.date.isoformat(), plan.shift), alert_info, notify_text, notify_kind)
        render_stats(plan)

        with st.expander("Шари карти", expanded=False):
            l1, l2, l3, l4, l5 = st.columns(5)
            show_risk = l1.toggle("Ризик (RR)", value=True)
            show_plan = l2.toggle("Комірки плану", value=True)
            show_labels = l3.toggle("Номери", value=True)
            show_traffic = l4.toggle("Трафік TomTom", value=False, help="Замінює карту ризику затором, усереднений за зміну")
            show_alert = l5.toggle("Повітряна тривога", value=False, help="Показує на карті тривоги, що були у зміні")

        list_col, map_col = st.columns([1.25, 2.3])
        with map_col:
            traffic_map = service.traffic.shift_mean(plan.date, plan.shift) if show_traffic else None
            alert_note = service.alerts.shift_summary(plan.date, plan.shift) if show_alert else None
            fmap = build_map(plan, geometry_by_cell(), show_risk, show_plan, show_labels, traffic_map, alert_note)
            st_folium(
                fmap,
                height=640,
                use_container_width=True,
                returned_objects=[],
                key=f"map-{plan.plan_hash[:10]}-{int(show_risk)}{int(show_plan)}{int(show_labels)}{int(show_traffic)}{int(show_alert)}",
            )
        with list_col:
            st.markdown(
                f'<div class="panel-h">Маршрут патрулювання</div><div class="panel-s">{plan.k} комірок за пріоритетом</div>',
                unsafe_allow_html=True,
            )
            render_plan_list(plan)

        st.divider()
        g1, g2 = st.columns([1, 2])
        with g1:
            render_level_chart(plan)
        with g2:
            st.markdown('<div class="panel-h">Усі комірки міста за рангом</div>', unsafe_allow_html=True)
            render_cells_table(plan)

        st.download_button(
            "Завантажити прогноз (CSV)",
            cells_export(plan).to_csv(index=False).encode("utf-8-sig"),
            file_name=f"forecast_{plan.date.isoformat()}_shift{plan.shift}.csv",
            mime="text/csv",
        )

with notif_tab:
    tabs.notifications_tab(service, plan_id)
with hist_tab:
    tabs.history_tab(service)
with quality_tab:
    tabs.quality_tab(service, plan)
with services_tab:
    tabs.services_tab(service)
