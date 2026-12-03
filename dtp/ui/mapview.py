"""Модуль побудови мапи: колір комірки = відносний ризик RR, комірки плану виділено й пронумеровано."""
from __future__ import annotations

from functools import lru_cache

import folium
from folium.features import DivIcon
from shapely import wkt
from shapely.geometry import mapping

from ..planning import PlanResult
from .theme import LEVEL_COLORS, RR_BINS, TRAFFIC_BINS, fmt_mu, fmt_p, fmt_rr, rr_color, station_svg, traffic_color


@lru_cache(maxsize=2048)
def _geometry(wkt_text: str) -> dict:
    return mapping(wkt.loads(wkt_text))


def _legend_html(traffic: bool = False) -> str:
    bins = TRAFFIC_BINS if traffic else RR_BINS
    title = "Втрата швидкості через затор (TomTom)" if traffic else "Відносний ризик ділянки (RR)"
    scale = "".join(
        f'<div style="flex:1;text-align:center"><div style="height:12px;background:{c}"></div>'
        f'<div style="font-size:11.5px;margin-top:3px;white-space:nowrap">{label}</div></div>'
        for _, c, label in bins
    )
    keys = "".join(
        f'<div style="display:flex;align-items:center;gap:6px">{station_svg(lv, "", 22)}{lv}</div>'
        for lv in ("Критичний", "Високий", "Середній", "Низький")
    )
    return (
        "<style>.leaflet-tile-pane{filter:grayscale(1) contrast(.88) brightness(1.1);}"
        ".leaflet-container{background:#dfe3df !important;font-family:'IBM Plex Sans','Segoe UI',Arial,sans-serif;}"
        ".leaflet-popup-content-wrapper,.leaflet-tooltip{border-radius:10px !important;box-shadow:0 4px 16px rgba(30,42,51,.25) !important;"
        "font-size:14px;color:#1e2a33;}"
        ".leaflet-bar a{border-radius:8px !important;}</style>"
        '<div style="position:fixed;bottom:24px;left:12px;z-index:9999;background:#fff;padding:12px 14px 13px;'
        "border-radius:18px;box-shadow:0 4px 16px rgba(30,42,51,.25);font:13.5px/1.4 'IBM Plex Sans','Segoe UI',Arial,sans-serif;color:#1e2a33;width:300px\">"
        f'<div style="font-weight:700;font-size:14px;margin-bottom:6px">{title}</div>'
        f'<div style="display:flex;gap:2px">{scale}</div>'
        '<div style="font-weight:700;font-size:14px;margin:12px 0 6px">Рівень ризику у плані</div>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:4px 10px">{keys}</div></div>'
    )


def build_map(
    plan: PlanResult,
    geometry_wkt: dict[int, str],
    show_risk: bool = True,
    show_plan: bool = True,
    show_labels: bool = True,
    traffic: dict[int, float] | None = None,
    alert_note: str | None = None,
) -> folium.Map:
    df = plan.cells
    center = [float(df["lat"].mean()), float(df["lon"].mean())]
    m = folium.Map(location=center, zoom_start=12, tiles="OpenStreetMap", zoom_control="topright", zoom_snap=0.1, zoom_delta=0.5, control_scale=True)
    m.fit_bounds([[float(df["lat"].min()), float(df["lon"].min())], [float(df["lat"].max()), float(df["lon"].max())]])

    def feature(r, plan_layer: bool) -> dict:
        return {
            "type": "Feature",
            "geometry": _geometry(geometry_wkt[int(r.cell_id)]),
            "properties": {
                "id": f"{int(r.cell_id)}",
                "district": str(r.district),
                "rank": f"{int(r.rank)}",
                "level": r.level,
                "mu": fmt_mu(r.mu_shift),
                "rr": fmt_rr(r.rr),
                "p": fmt_p(r.p),
                "_fill": rr_color(float(r.rr)),
                "_opacity": 0.12 if r.rr < 0.5 else 0.6,
                "_plan": plan_layer,
                "traffic": f"{traffic[int(r.cell_id)] * 100:.0f} %" if traffic else "—",
                "_tfill": traffic_color(traffic[int(r.cell_id)]) if traffic else "#dfe3df",
            },
        }

    def make_tooltip():
        # окремий екземпляр на кожен шар: спільний об'єкт folium ламає прив'язку
        return folium.GeoJsonTooltip(
            fields=["id", "district", "rank", "level", "mu", "rr", "p"] + (["traffic"] if traffic else []),
            aliases=["Ділянка", "Район", "Ранг", "Рівень", "μ за зміну", "RR", "P(≥1 ДТП)"] + (["Затор"] if traffic else []),
            sticky=True,
        )

    if traffic:
        feats = [feature(r, False) for r in df.itertuples()]
        folium.GeoJson(
            {"type": "FeatureCollection", "features": feats},
            name="Трафік (TomTom)",
            style_function=lambda f: {
                "fillColor": f["properties"]["_tfill"],
                "fillOpacity": 0.78,
                "color": "#aab3ae",
                "weight": 0.5,
            },
            tooltip=make_tooltip(),
        ).add_to(m)
    elif show_risk:
        feats = [feature(r, False) for r in df.itertuples()]
        folium.GeoJson(
            {"type": "FeatureCollection", "features": feats},
            name="Карта ризику (RR)",
            style_function=lambda f: {
                "fillColor": f["properties"]["_fill"],
                "fillOpacity": f["properties"]["_opacity"],
                "color": "#aab3ae",
                "weight": 0.5,
            },
            tooltip=make_tooltip(),
        ).add_to(m)

    if show_plan:
        pc = plan.plan_cells
        feats = [feature(r, True) for r in pc.itertuples()]
        folium.GeoJson(
            {"type": "FeatureCollection", "features": feats},
            name="Ділянки плану",
            style_function=lambda f: {
                "fillColor": f["properties"]["_fill"],
                "fillOpacity": 0.12 if traffic else 0.55,
                "color": "#0a3d62",
                "weight": 3.5,
            },
            tooltip=make_tooltip(),
        ).add_to(m)
        if show_labels:
            for r in pc.itertuples():
                html = f'<div style="filter:drop-shadow(0 2px 2px rgba(0,0,0,.45))">{station_svg(r.level, int(r.rank), 38)}</div>'
                folium.Marker([float(r.lat), float(r.lon)], icon=DivIcon(html=html, icon_size=(38, 38), icon_anchor=(19, 19))).add_to(m)

    # Межі вираховуємо після того, як iframe отримав справжню ширину (інакше карта виходить дрібною)
    b = [[float(df["lat"].min()), float(df["lon"].min())], [float(df["lat"].max()), float(df["lon"].max())]]
    m.get_root().script.add_child(
        folium.Element(
            f"(function(){{var b={b};"
            f"function fit(){{var m={m.get_name()};m.options.zoomSnap=0.1;m.options.zoomDelta=0.5;"
            "m.invalidateSize();m.fitBounds(b,{padding:[6,6]});}"
            "setTimeout(fit,80);setTimeout(fit,800);window.addEventListener('resize',fit);})();"
        )
    )
    m.get_root().html.add_child(folium.Element(_legend_html(bool(traffic))))
    if alert_note:
        m.get_root().html.add_child(
            folium.Element(
                '<div style="position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:9999;background:#c4202e;color:#fff;'
                "padding:7px 16px;border-radius:999px;box-shadow:0 4px 16px rgba(196,32,46,.35);"
                f"font:700 15px 'IBM Plex Sans','Segoe UI',Arial,sans-serif\">{alert_note}</div>"
            )
        )
    return m
