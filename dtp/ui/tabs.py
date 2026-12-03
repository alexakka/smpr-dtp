"""Вкладки: сповіщення, історія планів, якість прогнозу, дані та сервіси."""
from __future__ import annotations

from datetime import timedelta

import pandas as pd
import streamlit as st

from .. import db, repo
from ..config import shift_label, shift_start_dt
from ..forecast.base import ForecastUnavailable
from ..planning import PlanResult, coverage_metrics
from ..service import DispatchService
from .panels import format_dt


# --- Сповіщення --------------------------------------------------------------
def notifications_tab(service: DispatchService, current_plan_id: int | None) -> None:
    st.subheader("Журнал сповіщень")
    st.caption(
        "Повідомлення формуються для кожної комірки плану окремо для патрульної поліції та швидкої допомоги. "
        "Повторне сповіщення про той самий план не надсилається. Поки що канал один — журнал."
    )
    with db.session(service.cfg.db_path) as conn:
        df = repo.list_notifications(conn)
    if df.empty:
        st.info("Журнал порожній. Сповіщення з'являться після початку зміни в режимі «Поточна зміна».")
        return

    f1, f2, f3 = st.columns(3)
    scope = f1.selectbox("План", ["Усі плани", "Поточний план"], index=0 if current_plan_id is None else 1)
    recipient = f2.selectbox("Отримувач", ["Усі", "patrol", "ambulance"], format_func=lambda x: {
        "Усі": "Усі", "patrol": "Патрульна поліція", "ambulance": "Швидка допомога"}[x])
    levels = f3.multiselect("Рівень", ["Критичний", "Високий", "Середній", "Низький"], default=[], placeholder="Усі рівні")
    view = df
    if scope == "Поточний план" and current_plan_id is not None:
        view = view[view["plan_id"] == current_plan_id]
    if recipient != "Усі":
        view = view[view["recipient"] == recipient]
    if levels:
        view = view[view["level"].isin(levels)]

    m1, m2, m3 = st.columns(3)
    m1.metric("Повідомлень у вибірці", len(view))
    m2.metric("Патрульна поліція", int((view["recipient"] == "patrol").sum()))
    m3.metric("Швидка допомога", int((view["recipient"] == "ambulance").sum()))

    shown = view.drop(columns=["plan_id"]).copy()
    shown["shift"] = shown["shift"].map(shift_label)
    st.dataframe(
        shown,
        hide_index=True,
        width="stretch",
        height=420,
        column_config={
            "id": "№",
            "created_at": "Створено",
            "date": "Дата",
            "shift": "Зміна",
            "recipient": "Отримувач",
            "rank": "Ранг",
            "cell_id": "Ділянка",
            "level": "Рівень",
            "mu": st.column_config.NumberColumn("μ", format="%.5f"),
            "rr": st.column_config.NumberColumn("RR", format="%.2f"),
            "channel": "Канал",
            "status": "Статус",
            "text": st.column_config.TextColumn("Текст повідомлення", width="large"),
        },
    )
    st.download_button(
        "Завантажити журнал (CSV)",
        shown.to_csv(index=False).encode("utf-8-sig"),
        file_name="notifications.csv",
        mime="text/csv",
    )


# --- Історія планів -----------------------------------------------------------
def history_tab(service: DispatchService) -> None:
    st.subheader("Історія планів")
    with db.session(service.cfg.db_path) as conn:
        plans = repo.list_plans(conn)
    if plans.empty:
        st.info("Збережених планів ще немає.")
        return
    shown = plans.copy()
    shown["shift"] = shown["shift"].map(shift_label)
    shown["mode"] = shown["mode"].map({"auto": "Поточна зміна", "manual": "Вибір зміни"})
    st.dataframe(
        shown,
        hide_index=True,
        width="stretch",
        height=280,
        column_config={
            "id": "№",
            "created_at": "Створено",
            "date": "Дата",
            "shift": "Зміна",
            "k": "k",
            "mode": "Режим",
            "source": "Джерело прогнозу",
            "hash": "Хеш плану",
            "notifications": "Повідомлень",
        },
    )
    pid = st.selectbox(
        "Переглянути вміст плану",
        plans["id"].tolist(),
        format_func=lambda i: f"№{i} · {plans.loc[plans['id'] == i, 'date'].iloc[0]} · "
        f"{shift_label(int(plans.loc[plans['id'] == i, 'shift'].iloc[0]))}",
    )
    with db.session(service.cfg.db_path) as conn:
        cells = repo.plan_cells(conn, int(pid))
    st.dataframe(
        cells,
        hide_index=True,
        width="stretch",
        column_config={
            "rank": "Ранг",
            "cell_id": "Ділянка",
            "level": "Рівень",
            "mu": st.column_config.NumberColumn("μ", format="%.5f"),
            "rr": st.column_config.NumberColumn("RR", format="%.2f"),
            "p": st.column_config.NumberColumn("P(≥1 ДТП)", format="%.4f"),
            "district": "Район",
            "lat": st.column_config.NumberColumn("Широта", format="%.5f"),
            "lon": st.column_config.NumberColumn("Довгота", format="%.5f"),
        },
    )


# --- Якість -------------------------------------------------------------------
def quality_tab(service: DispatchService, plan: PlanResult | None) -> None:
    st.subheader("Якість прогнозу")
    st.markdown(
        "Ретроспективна перевірка порівнює план зміни з фактичними ДТП:\n\n"
        "- **P** — повнота охоплення: частка фактичних ДТП, що сталися в обраних ділянках;\n"
        "- **A** — індекс точності: P / (k / N); A = 1 відповідає випадковому вибору."
    )
    if plan is None:
        st.info("Оберіть зміну, для якої є прогноз.")
        return
    s = plan.summary
    st.markdown(f"**Обрана зміна:** {plan.label}, k = {plan.k}")
    c1, c2 = st.columns(2)
    c1.metric("Очікуваний індекс A (за прогнозом)", f"{s['expected_uplift']:.1f}×")
    c2.metric("Очікувана частка ДТП у плані (за прогнозом)", f"{s['coverage_share'] * 100:.1f}%")
    st.caption("Це оцінки самої моделі, а не фактичні результати.")

    start = shift_start_dt(service.cfg, plan.date, plan.shift)
    end = start + timedelta(hours=6)
    if end > service.now():
        st.info("Зміна ще не завершилась: фактичні ДТП з'являться після її закінчення.", icon=":material/schedule:")
        return
    acc = service.accidents.load_between(start, end)
    in_plan = set(plan.plan_cells["cell_id"].astype(int))
    res = coverage_metrics(in_plan, acc["cell_id"].tolist(), s["n_cells"], plan.k)
    m1, m2, m3 = st.columns(3)
    m1.metric("ДТП за зміну", res["n_total"])
    m2.metric("P", f"{res['P'] * 100:.1f}%" if res["P"] is not None else "—")
    m3.metric("A", f"{res['A']:.1f}×" if res["A"] is not None else "—")
    if acc.empty:
        st.caption("За цю зміну ДТП не зафіксовано, тому P та A не обчислюються.")
        return
    rank_of = dict(zip(plan.cells["cell_id"].astype(int), plan.cells["rank"].astype(int)))
    table = acc.assign(
        accident_datetime=pd.to_datetime(acc["accident_datetime"]).dt.strftime("%d.%m.%Y %H:%M"),
        rank=acc["cell_id"].astype(int).map(rank_of),
        in_plan=acc["cell_id"].astype(int).isin(in_plan),
    )[["accident_datetime", "cell_id", "rank", "in_plan", "accident_type", "main_cause"]]
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        column_config={
            "accident_datetime": "Час",
            "cell_id": "Ділянка",
            "rank": st.column_config.NumberColumn("Ранг комірки"),
            "in_plan": st.column_config.CheckboxColumn("У плані"),
            "accident_type": "Вид ДТП",
            "main_cause": "Основна причина",
        },
    )


# --- Дані та сервіси -----------------------------------------------------------
def services_tab(service: DispatchService) -> None:
    cfg = service.cfg
    st.subheader("Джерела даних і сервіси")
    with db.session(cfg.db_path) as conn:
        coll = repo.list_collectors(conn)
        counts = repo.table_counts(conn)

    mode_map = {"live": "працює", "paused": "призупинено"}
    for r in coll.itertuples():
        with st.container(border=True):
            a, b, c = st.columns([3, 5, 2])
            a.markdown(f"**{r.title}**  \n<span class='muted'>{r.schedule}</span>", unsafe_allow_html=True)
            def _s(v):
                return "" if v is None or (isinstance(v, float) and v != v) else str(v)

            last = " · ".join(x for x in (_s(r.last_status), _s(r.message)) if x)
            b.markdown(
                f"Режим: **{mode_map.get(r.mode, r.mode)}**  \n"
                f"<span class='muted'>Останній запуск: {format_dt(r.last_run)}"
                f"{' · ' + last if last else ''}</span>",
                unsafe_allow_html=True,
            )
            if r.key != "scheduler" and c.button("Запустити зараз", key=f"run_{r.key}", width="stretch"):
                ok, msg = service.run_collector(r.key)
                (st.success if ok else st.warning)(msg)

    st.divider()
    st.subheader("Модель прогнозування")
    info = service.model_provider.describe()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Модель", "XGBoost (M3)")
    c2.metric("Навчена до", info.get("trained_until", "—"))
    c3.metric("Ознак", info.get("n_features", "—"))
    c4.metric("Дерев", info.get("n_rounds", "—"))
    st.caption(
        f"Функція втрат: {info.get('objective', '—')}."
    )
    if info.get("features"):
        with st.expander("Список ознак моделі"):
            st.write(", ".join(info["features"]))
    csv_info = service.csv_provider.describe()
    st.caption(f"Готовий прогноз: файл {csv_info.get('file')} · дати: {', '.join(csv_info.get('dates', [])) or '—'}")

    st.divider()
    st.subheader("Сховище")
    st.dataframe(
        [{"Таблиця": k, "Записів": v} for k, v in counts.items()],
        hide_index=True,
        width="stretch",
    )
    st.caption(f"База даних: {cfg.db_path.name}")

    st.divider()
    st.subheader("Обслуговування")
    b1, b2 = st.columns(2)
    if b1.button("Запустити розрахунок поточної зміни", width="stretch",
                 help="Те саме, що виконує планувальник на початку зміни. Якщо план уже є, повідомлення вдруге не надсилаються."):
        try:
            res = service.run_shift_job()
            st.session_state.pop("job_key", None)
            (st.success if res.dispatch.status == "sent" else st.info)(f"{res.plan.label}: {res.dispatch.reason}")
        except ForecastUnavailable as exc:
            st.error(f"Прогноз недоступний: {exc}")
    confirm = b2.checkbox("Підтверджую очищення журналу планів і сповіщень")
    if b2.button("Очистити журнал", disabled=not confirm, width="stretch"):
        service.reset_journal()
        st.session_state.pop("job_key", None)
        st.success("Журнал планів і сповіщень очищено.")
