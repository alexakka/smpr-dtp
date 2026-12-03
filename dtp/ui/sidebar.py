"""Бічна панель: режим, дата/зміна, k, кнопка «Оновити прогноз»."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import streamlit as st

from ..config import SHIFTS_PER_DAY, shift_label, shift_of
from ..service import DispatchService
from .theme import logo_mark_svg

MODE_AUTO = "Поточна зміна"
MODE_MANUAL = "Вибір зміни"


@dataclass
class ViewState:
    mode: str  # auto | manual
    date: date
    shift: int
    k: int
    applied: bool  # у ручному режимі: щойно натиснуто «Оновити прогноз»


def render_sidebar(service: DispatchService) -> ViewState:
    cfg = service.cfg
    sb = st.sidebar
    sb.markdown(f'<div class="sb-brand">{logo_mark_svg(40, True)}<span>Панель керування</span></div>', unsafe_allow_html=True)
    # sb.title("Керування")
    mode_label = sb.radio(
        "Режим роботи",
        [MODE_AUTO, MODE_MANUAL],
        key="mode",
        help="«Поточна зміна» працює автоматично. «Вибір зміни» — планування наперед або перегляд прикладів.",
    )
    now = service.now()
    dates = service.available_dates()

    if mode_label == MODE_AUTO:
        d, shift = now.date(), shift_of(now)
        sb.markdown(
            f'<div class="sb-clock"><div class="t">{now:%H:%M}</div>'
            f'<div class="d">{now:%d.%m.%Y}</div><div class="d">Зміна {shift_label(shift)}</div></div>',
            unsafe_allow_html=True,
        )
        k = sb.slider(
            "Кількість комірок у плані (k)",
            1,
            cfg.max_k,
            cfg.default_k,
            key="k_auto",
            help="За замовчуванням 10. Зміна k перебудовує вибір комірок; повідомлення вдруге не надсилаються.",
        )
        if k != cfg.default_k:
            sb.caption(f"Повідомлення на початку зміни сформовано для k = {cfg.default_k}.")
        return ViewState("auto", d, shift, int(k), False)

    default_date = now.date()
    default_shift = shift_of(now)
    with sb.form("manual_form"):
        d_in = st.date_input("Дата", value=default_date, key="m_date", format="DD.MM.YYYY")
        shift_in = st.selectbox(
            "Зміна",
            list(range(SHIFTS_PER_DAY)),
            index=default_shift,
            format_func=shift_label,
            key="m_shift",
        )
        k_in = st.number_input("Кількість комірок у плані (k)", 1, cfg.max_k, cfg.default_k, key="m_k")
        submitted = st.form_submit_button("Оновити прогноз", type="primary", width="stretch")
    if submitted:
        st.session_state["manual_applied"] = (d_in, int(shift_in), int(k_in))
    applied = st.session_state.get("manual_applied") or (default_date, default_shift, cfg.default_k)
    sb.caption("У цьому режимі сповіщення не надсилаються.")
    return ViewState("manual", applied[0], applied[1], applied[2], bool(submitted))
