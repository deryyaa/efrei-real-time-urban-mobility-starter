"""Tableau de bord métier interactif — Real-Time Urban Mobility Intelligence (Paris)."""
from __future__ import annotations

import os
from typing import Any

import folium
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit_folium import st_folium

from frontend.api_client import ApiClientError, MobilityApiClient
from frontend.utils import (
    BATTERY_COLORS,
    build_vehicle_popup_html,
    format_battery_label,
    format_timestamp,
    format_vehicle_status,
    get_battery_color,
)

PARIS_CENTER = (48.8566, 2.3522)

st.set_page_config(
    page_title="Urban Mobility Intelligence — Paris",
    page_icon="🚲",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    /* Mise en page globale */
    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2.5rem;
        max-width: 1450px;
    }

    /* En-tête Hero */
    .hero-banner {
        background: linear-gradient(135deg, #0F172A 0%, #1E293B 55%, #0C4A6E 100%);
        border: 1px solid rgba(56, 189, 248, 0.25);
        border-radius: 16px;
        padding: 1.35rem 1.75rem;
        margin-bottom: 1.25rem;
        box-shadow: 0 10px 30px rgba(0, 0, 0, 0.35);
    }
    .hero-top {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.75rem;
    }
    .hero-title {
        font-size: 1.75rem;
        font-weight: 800;
        color: #F8FAFC;
        letter-spacing: -0.02em;
        margin: 0;
    }
    .hero-subtitle {
        color: #94A3B8;
        font-size: 0.92rem;
        margin-top: 0.3rem;
    }
    .live-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.45rem;
        background: rgba(34, 197, 94, 0.14);
        border: 1px solid rgba(34, 197, 94, 0.45);
        color: #4ADE80;
        padding: 0.32rem 0.8rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 700;
        letter-spacing: 0.05em;
        text-transform: uppercase;
    }
    .live-dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: #22C55E;
        box-shadow: 0 0 8px #22C55E;
    }

    /* Barre méta (Ingestion + Météo) */
    .meta-strip {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
        gap: 0.85rem;
        margin-bottom: 1.25rem;
    }
    .meta-card {
        background: #111827;
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 12px;
        padding: 0.8rem 1.1rem;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.75rem;
    }
    .meta-label {
        color: #94A3B8;
        font-size: 0.75rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        font-weight: 600;
    }
    .meta-value {
        color: #F8FAFC;
        font-size: 0.95rem;
        font-weight: 600;
        margin-top: 0.15rem;
    }
    .weather-items {
        display: flex;
        flex-wrap: wrap;
        gap: 1.1rem;
        align-items: center;
        font-size: 0.92rem;
        color: #E2E8F0;
        font-weight: 600;
    }

    /* Cartes KPI */
    .kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 0.9rem;
        margin-bottom: 1rem;
    }
    @media (max-width: 1000px) {
        .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    .kpi-card {
        background: linear-gradient(180deg, #131C31 0%, #0F172A 100%);
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-top: 3px solid var(--accent, #38BDF8);
        border-radius: 14px;
        padding: 1rem 1.15rem;
        transition: transform 0.15s ease, border-color 0.15s ease;
    }
    .kpi-card:hover {
        transform: translateY(-2px);
        border-color: rgba(56, 189, 248, 0.4);
    }
    .kpi-label {
        font-size: 0.76rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #94A3B8;
        font-weight: 600;
    }
    .kpi-value {
        font-size: 1.85rem;
        font-weight: 800;
        color: #F8FAFC;
        margin-top: 0.25rem;
        font-variant-numeric: tabular-nums;
        line-height: 1.15;
    }
    .kpi-sub {
        font-size: 0.8rem;
        color: #94A3B8;
        margin-top: 0.3rem;
    }
    .kpi-sub-alert {
        color: #F87171;
        font-weight: 600;
    }
    .kpi-sub-good {
        color: #4ADE80;
        font-weight: 600;
    }

    /* Encadré focus critique dans la sidebar */
    .critical-box {
        background: rgba(239, 68, 68, 0.12);
        border: 1px solid rgba(239, 68, 68, 0.4);
        border-radius: 10px;
        padding: 0.65rem 0.8rem;
        margin-bottom: 0.75rem;
        font-size: 0.82rem;
        color: #FCA5A5;
    }

    /* Légende batterie */
    .legend-row {
        display: flex;
        align-items: center;
        gap: 0.5rem;
        font-size: 0.84rem;
        color: #CBD5E1;
        margin: 0.25rem 0;
    }
    .legend-dot {
        width: 11px;
        height: 11px;
        border-radius: 50%;
        display: inline-block;
    }

    /* Onglets plus élégants */
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.5rem;
        background: #111827;
        padding: 0.35rem;
        border-radius: 12px;
        border: 1px solid rgba(148, 163, 184, 0.16);
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px;
        padding: 0.5rem 1.1rem;
        font-weight: 600;
        color: #94A3B8;
    }
    .stTabs [aria-selected="true"] {
        background: rgba(56, 189, 248, 0.16) !important;
        color: #38BDF8 !important;
    }

    /* Cadre de section */
    .section-title {
        font-size: 1.05rem;
        font-weight: 700;
        color: #E2E8F0;
        margin: 0.6rem 0 0.2rem 0;
    }
</style>
"""


def _apply_plotly_theme(fig: go.Figure, height: int = 340) -> go.Figure:
    """Harmonise tous les graphiques Plotly avec le thème sombre du centre de contrôle."""
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(17, 24, 39, 0.85)",
        plot_bgcolor="rgba(17, 24, 39, 0.0)",
        font={"family": "Inter, system-ui, sans-serif", "color": "#E2E8F0", "size": 12},
        title={"font": {"size": 15, "color": "#F8FAFC"}, "x": 0.02},
        margin={"l": 20, "r": 20, "t": 52, "b": 24},
        height=height,
        xaxis={"gridcolor": "rgba(148, 163, 184, 0.12)", "zerolinecolor": "rgba(148, 163, 184, 0.2)"},
        yaxis={"gridcolor": "rgba(148, 163, 184, 0.12)", "zerolinecolor": "rgba(148, 163, 184, 0.2)"},
    )
    return fig


def _fmt_int(value: Any) -> str:
    return f"{int(value or 0):,}".replace(",", " ")


@st.cache_resource
def get_api_client() -> MobilityApiClient:
    return MobilityApiClient(base_url=os.getenv("API_BASE_URL", "http://localhost:8000"))


@st.cache_data(ttl=30, show_spinner=False)
def fetch_kpis(_client: MobilityApiClient) -> dict[str, Any]:
    return _client.get_kpis()


@st.cache_data(ttl=30, show_spinner=False)
def fetch_vehicle_types(_client: MobilityApiClient) -> list[str]:
    return _client.get_vehicle_types()


@st.cache_data(ttl=30, show_spinner=False)
def fetch_distributions(_client: MobilityApiClient) -> dict[str, Any]:
    return _client.get_distributions()


@st.cache_data(ttl=30, show_spinner=False)
def fetch_history(_client: MobilityApiClient, hours: int) -> dict[str, Any]:
    return _client.get_history(hours=hours, limit=250)


@st.cache_data(ttl=30, show_spinner=False)
def fetch_vehicles(
    _client: MobilityApiClient,
    *,
    min_battery: float | None,
    max_battery: float | None,
    battery_category: str | None,
    min_range_km: float | None,
    available_only: bool | None,
    is_disabled: bool | None,
    is_reserved: bool | None,
    vehicle_type: str | None,
    limit: int,
) -> dict[str, Any]:
    return _client.get_vehicles(
        min_battery=min_battery,
        max_battery=max_battery,
        battery_category=battery_category,
        min_range_km=min_range_km,
        available_only=available_only,
        is_disabled=is_disabled,
        is_reserved=is_reserved,
        vehicle_type=vehicle_type,
        limit=limit,
    )


def render_paris_map(vehicles: list[dict[str, Any]], max_markers: int) -> folium.Map:
    """Construit la carte Folium de Paris (OpenStreetMap sans clé API) avec coloration batterie."""
    m = folium.Map(location=PARIS_CENTER, zoom_start=12, tiles="OpenStreetMap")

    for vehicle in vehicles[:max_markers]:
        lat = vehicle.get("lat")
        lon = vehicle.get("lon")
        if lat is None or lon is None:
            continue
        color = get_battery_color(vehicle.get("battery_category"), vehicle.get("battery_percent"))
        popup = folium.Popup(build_vehicle_popup_html(vehicle), max_width=290)
        folium.CircleMarker(
            location=(lat, lon),
            radius=5,
            color="#0F172A",
            fill=True,
            fill_color=color,
            fill_opacity=0.88,
            weight=1,
            popup=popup,
        ).add_to(m)

    return m


def _render_kpi_cards(kpis: dict[str, Any], total_matching: int) -> None:
    total = int(kpis.get("total_vehicles") or 0)
    available = int(kpis.get("available_vehicles") or 0)
    avail_pct = round((available / total) * 100.0, 1) if total > 0 else 0.0
    critical = int(kpis.get("critical_battery_vehicles") or 0)
    crit_pct = round((critical / total) * 100.0, 1) if total > 0 else 0.0
    disabled = int(kpis.get("disabled_vehicles") or 0)
    reserved = int(kpis.get("reserved_vehicles") or 0)
    avg_bat = kpis.get("avg_battery_percent")
    avg_rng = kpis.get("avg_range_km")

    avg_bat_str = f"{avg_bat:.1f} %" if avg_bat is not None else "N/A"
    avg_rng_str = f"{avg_rng:.1f} km" if avg_rng is not None else "N/A"
    crit_sub_class = "kpi-sub kpi-sub-alert" if critical > 0 else "kpi-sub kpi-sub-good"
    crit_sub_text = f"{crit_pct} % de la flotte · Recharge prioritaire" if critical > 0 else "Aucun véhicule critique"

    html = f"""
    <div class="kpi-grid">
        <div class="kpi-card" style="--accent:#38BDF8;">
            <div class="kpi-label">Total Flotte Paris</div>
            <div class="kpi-value">{_fmt_int(total)}</div>
            <div class="kpi-sub">Véhicules actifs géolocalisés</div>
        </div>
        <div class="kpi-card" style="--accent:#22C55E;">
            <div class="kpi-label">Disponibles (estimé)</div>
            <div class="kpi-value">{_fmt_int(available)}</div>
            <div class="kpi-sub kpi-sub-good">{avail_pct} % de la flotte</div>
        </div>
        <div class="kpi-card" style="--accent:#A855F7;">
            <div class="kpi-label">Batterie moyenne</div>
            <div class="kpi-value">{avg_bat_str}</div>
            <div class="kpi-sub">Charge globale du parc</div>
        </div>
        <div class="kpi-card" style="--accent:#EF4444;">
            <div class="kpi-label">Critiques (&lt; 20 %)</div>
            <div class="kpi-value">{_fmt_int(critical)}</div>
            <div class="{crit_sub_class}">{crit_sub_text}</div>
        </div>
    </div>
    <div class="kpi-grid">
        <div class="kpi-card" style="--accent:#F97316;">
            <div class="kpi-label">Autonomie moyenne</div>
            <div class="kpi-value">{avg_rng_str}</div>
            <div class="kpi-sub">Distance estimée restante</div>
        </div>
        <div class="kpi-card" style="--accent:#EF4444;">
            <div class="kpi-label">Désactivés</div>
            <div class="kpi-value">{_fmt_int(disabled)}</div>
            <div class="kpi-sub">Hors service / maintenance</div>
        </div>
        <div class="kpi-card" style="--accent:#EAB308;">
            <div class="kpi-label">Réservés</div>
            <div class="kpi-value">{_fmt_int(reserved)}</div>
            <div class="kpi-sub">En cours de réservation</div>
        </div>
        <div class="kpi-card" style="--accent:#06B6D4;">
            <div class="kpi-label">Sélection filtrée</div>
            <div class="kpi-value">{_fmt_int(total_matching)}</div>
            <div class="kpi-sub">Correspondant aux filtres actifs</div>
        </div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    client = get_api_client()

    # ------------------------------------------------------------------
    # Barre latérale : centre de filtres
    # ------------------------------------------------------------------
    with st.sidebar:
        st.markdown("### 🚲 Mobility Control")
        st.caption("Dott GBFS Paris · Open-Meteo")

        if st.button("🔄 Actualiser les données", use_container_width=True, type="primary"):
            st.cache_data.clear()
            st.rerun()

        auto_refresh = st.toggle("Actualisation auto (60 s)", value=False)
        st.divider()

        st.markdown("#### 🚨 Cas d'usage prioritaire")
        critical_only = st.checkbox(
            "Batterie critique (< 20 %) uniquement",
            value=False,
            help="Isole immédiatement tous les véhicules dont la batterie est inférieure à 20 %.",
        )

        if critical_only:
            min_battery: float | None = None
            max_battery: float | None = None
            battery_category: str | None = "critical"
            st.markdown(
                "<div class='critical-box'><b>Filtre critique actif</b><br>"
                "Affichage ciblé des véhicules sous le seuil de 20 %.</div>",
                unsafe_allow_html=True,
            )
        else:
            battery_range = st.slider(
                "Plage de batterie (%)",
                min_value=0,
                max_value=100,
                value=(0, 100),
                step=5,
            )
            min_battery = float(battery_range[0]) if battery_range[0] > 0 else None
            max_battery = float(battery_range[1]) if battery_range[1] < 100 else None
            battery_category = None

        st.markdown("#### 🎛️ Filtres avancés")
        min_range = st.slider(
            "Autonomie minimale (km)",
            min_value=0,
            max_value=80,
            value=0,
            step=5,
        )
        min_range_km = float(min_range) if min_range > 0 else None

        availability_choice = st.selectbox(
            "Statut opérationnel",
            options=[
                "Tous",
                "Disponibles uniquement",
                "Indisponibles uniquement",
                "Désactivés uniquement",
                "Réservés uniquement",
            ],
        )
        available_only: bool | None = None
        is_disabled: bool | None = None
        is_reserved: bool | None = None
        if availability_choice == "Disponibles uniquement":
            available_only = True
        elif availability_choice == "Indisponibles uniquement":
            available_only = False
        elif availability_choice == "Désactivés uniquement":
            is_disabled = True
        elif availability_choice == "Réservés uniquement":
            is_reserved = True

        try:
            types_available = fetch_vehicle_types(client)
        except ApiClientError:
            types_available = []

        selected_type = st.selectbox("Type de véhicule", options=["Tous", *types_available])
        vehicle_type = None if selected_type == "Tous" else selected_type

        history_hours = st.selectbox(
            "Fenêtre historique",
            options=[6, 12, 24, 48, 72, 168],
            index=2,
            format_func=lambda h: f"{h} dernières heures" if h < 168 else "7 derniers jours",
        )

        max_map_markers = st.slider(
            "Points max. sur la carte",
            min_value=100,
            max_value=2000,
            value=600,
            step=100,
        )

        st.divider()
        st.markdown("#### 🎨 Légende batterie")
        st.markdown(
            f"""
            <div class="legend-row"><span class="legend-dot" style="background:{BATTERY_COLORS['critical']};"></span>Critique — moins de 20 %</div>
            <div class="legend-row"><span class="legend-dot" style="background:{BATTERY_COLORS['low']};"></span>Faible — 20 % à 40 %</div>
            <div class="legend-row"><span class="legend-dot" style="background:{BATTERY_COLORS['ok']};"></span>Correct — 40 % et plus</div>
            <div class="legend-row"><span class="legend-dot" style="background:{BATTERY_COLORS['unknown']};"></span>Inconnu</div>
            """,
            unsafe_allow_html=True,
        )

    # ------------------------------------------------------------------
    # Chargement temps réel depuis l'API FastAPI
    # ------------------------------------------------------------------
    try:
        kpis = fetch_kpis(client)
        distributions = fetch_distributions(client)
        history = fetch_history(client, hours=history_hours)
        vehicles_payload = fetch_vehicles(
            client,
            min_battery=min_battery,
            max_battery=max_battery,
            battery_category=battery_category,
            min_range_km=min_range_km,
            available_only=available_only,
            is_disabled=is_disabled,
            is_reserved=is_reserved,
            vehicle_type=vehicle_type,
            limit=max(max_map_markers, 1000),
        )
    except ApiClientError as exc:
        st.error(
            f"Impossible de joindre l'API backend FastAPI (`{client.base_url}`).\n\n"
            f"Détail : {exc}"
        )
        st.stop()

    # ------------------------------------------------------------------
    # En-tête Hero + Bandeau Ingestion / Météo
    # ------------------------------------------------------------------
    st.markdown(
        """
        <div class="hero-banner">
            <div class="hero-top">
                <div>
                    <div class="hero-title">Real-Time Urban Mobility Intelligence</div>
                    <div class="hero-subtitle">
                        Plateforme de supervision de la flotte libre-service à Paris · Pipeline ETL Dott GBFS &amp; Open-Meteo · PostgreSQL &amp; Cassandra
                    </div>
                </div>
                <div class="live-pill"><span class="live-dot"></span>Live · Paris</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    last_ing = format_timestamp(kpis.get("last_ingestion_ts"))
    ing_status = (kpis.get("last_ingestion_status") or "N/A").upper()
    weather = kpis.get("weather") or {}
    if weather:
        weather_html = (
            f"<div class='weather-items'>"
            f"<span>🌡️ {weather.get('temperature_c', 'N/A')} °C</span>"
            f"<span>💧 {weather.get('humidity_percent', 'N/A')} %</span>"
            f"<span>🌧️ {weather.get('precipitation_mm', 'N/A')} mm</span>"
            f"<span>💨 {weather.get('wind_speed_kmh', 'N/A')} km/h</span>"
            f"</div>"
        )
    else:
        weather_html = "<div class='meta-value'>Indisponible</div>"

    st.markdown(
        f"""
        <div class="meta-strip">
            <div class="meta-card">
                <div>
                    <div class="meta-label">Dernière ingestion ETL</div>
                    <div class="meta-value">🕒 {last_ing} · Statut {ing_status}</div>
                </div>
            </div>
            <div class="meta-card">
                <div>
                    <div class="meta-label">Conditions météo — Paris (Open-Meteo)</div>
                    {weather_html}
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ------------------------------------------------------------------
    # Cartes KPI
    # ------------------------------------------------------------------
    vehicles_list = vehicles_payload.get("vehicles", [])
    total_matching = int(vehicles_payload.get("total_matching", 0))
    _render_kpi_cards(kpis, total_matching)
    st.caption(f"ℹ️ {kpis.get('availability_rule', '')}")

    # ------------------------------------------------------------------
    # Onglets métier
    # ------------------------------------------------------------------
    tab_map, tab_stats, tab_history = st.tabs(
        [
            "🗺️ Carte & Flotte temps réel",
            "📊 Analyses & Distributions",
            f"⏱️ Historique Cassandra ({history_hours} h)",
        ]
    )

    # === ONGLET 1 : CARTE + TABLEAU ===
    with tab_map:
        displayed_count = min(len(vehicles_list), max_map_markers)
        st.markdown(
            f"<div class='section-title'>Géolocalisation des véhicules à Paris "
            f"({displayed_count} affichés sur {_fmt_int(total_matching)} filtrés)</div>",
            unsafe_allow_html=True,
        )
        st.caption("Cliquez sur un marqueur pour ouvrir sa fiche détaillée (batterie, autonomie, statut, dernière remontée).")

        if vehicles_list:
            paris_map = render_paris_map(vehicles_list, max_markers=max_map_markers)
            st_folium(paris_map, width=None, height=500, returned_objects=[])
        else:
            st.warning("Aucun véhicule ne correspond aux filtres sélectionnés.")

        st.markdown("<div class='section-title'>Liste détaillée des véhicules filtrés</div>", unsafe_allow_html=True)
        if vehicles_list:
            table_df = pd.DataFrame(vehicles_list)
            table_df["statut"] = [format_vehicle_status(v) for v in vehicles_list]
            table_df["categorie_batterie"] = table_df["battery_category"].map(format_battery_label)
            display_cols = [
                "bike_id",
                "vehicle_type_id",
                "battery_percent",
                "categorie_batterie",
                "range_km",
                "statut",
                "lat",
                "lon",
                "last_reported",
            ]
            existing_cols = [c for c in display_cols if c in table_df.columns]
            export_df = table_df[existing_cols]

            dl_col1, dl_col2 = st.columns([4, 1])
            with dl_col1:
                st.caption(f"Trié par batterie croissante pour repérer immédiatement les véhicules critiques.")
            with dl_col2:
                st.download_button(
                    label="⬇️ Exporter CSV",
                    data=export_df.to_csv(index=False).encode("utf-8"),
                    file_name="paris_mobility_vehicles.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

            st.dataframe(
                export_df,
                use_container_width=True,
                height=340,
                hide_index=True,
            )
        else:
            st.caption("Aucune donnée à afficher.")

    # === ONGLET 2 : ANALYSES & DISTRIBUTIONS ===
    with tab_stats:
        c1, c2 = st.columns(2)
        with c1:
            bat_hist_df = pd.DataFrame(distributions.get("battery_histogram", []))
            if not bat_hist_df.empty:
                fig_bat = px.bar(
                    bat_hist_df,
                    x="label",
                    y="count",
                    text="count",
                    color="label",
                    color_discrete_map={
                        "0-20%": BATTERY_COLORS["critical"],
                        "20-40%": BATTERY_COLORS["low"],
                        "40-60%": "#84CC16",
                        "60-80%": BATTERY_COLORS["ok"],
                        "80-100%": "#15803D",
                        "Inconnu": BATTERY_COLORS["unknown"],
                    },
                    title="Répartition des niveaux de batterie",
                    labels={"label": "Tranche batterie", "count": "Véhicules"},
                )
                fig_bat.update_traces(textposition="outside")
                fig_bat.update_layout(showlegend=False)
                st.plotly_chart(_apply_plotly_theme(fig_bat), use_container_width=True)

        with c2:
            rng_hist_df = pd.DataFrame(distributions.get("range_histogram", []))
            if not rng_hist_df.empty:
                fig_rng = px.bar(
                    rng_hist_df,
                    x="label",
                    y="count",
                    text="count",
                    title="Distribution des autonomies (km)",
                    labels={"label": "Tranche d'autonomie", "count": "Véhicules"},
                    color_discrete_sequence=["#38BDF8"],
                )
                fig_rng.update_traces(textposition="outside")
                st.plotly_chart(_apply_plotly_theme(fig_rng), use_container_width=True)

        c3, c4 = st.columns(2)
        with c3:
            status_df = pd.DataFrame(distributions.get("status_breakdown", []))
            if not status_df.empty:
                fig_status = px.pie(
                    status_df,
                    names="label",
                    values="count",
                    hole=0.55,
                    title="Répartition des statuts opérationnels",
                    color="label",
                    color_discrete_map={
                        "Disponible": "#22C55E",
                        "Désactivé": "#EF4444",
                        "Réservé": "#F59E0B",
                    },
                )
                fig_status.update_traces(textinfo="percent+label")
                st.plotly_chart(_apply_plotly_theme(fig_status), use_container_width=True)

        with c4:
            cat_df = pd.DataFrame(distributions.get("battery_categories", []))
            if not cat_df.empty:
                cat_df["label_fr"] = cat_df["label"].map(format_battery_label)
                fig_cat = px.pie(
                    cat_df,
                    names="label_fr",
                    values="count",
                    hole=0.55,
                    title="Catégories de charge (Critique / Faible / Correct)",
                    color="label_fr",
                    color_discrete_map={
                        "Critique (< 20 %)": BATTERY_COLORS["critical"],
                        "Faible (20–40 %)": BATTERY_COLORS["low"],
                        "Correct (≥ 40 %)": BATTERY_COLORS["ok"],
                        "Inconnu": BATTERY_COLORS["unknown"],
                    },
                )
                fig_cat.update_traces(textinfo="percent+label")
                st.plotly_chart(_apply_plotly_theme(fig_cat), use_container_width=True)

        types_df = pd.DataFrame(distributions.get("vehicle_types", []))
        if not types_df.empty:
            fig_types = px.bar(
                types_df,
                x="label",
                y="count",
                text="count",
                title="Répartition de la flotte par type de véhicule",
                labels={"label": "Type de véhicule", "count": "Véhicules"},
                color_discrete_sequence=["#818CF8"],
            )
            fig_types.update_traces(textposition="outside")
            st.plotly_chart(_apply_plotly_theme(fig_types, height=300), use_container_width=True)

    # === ONGLET 3 : HISTORIQUE CASSANDRA ===
    with tab_history:
        source_label = (history.get("source") or "N/A").upper()
        st.caption(
            f"Source temporelle active : **{source_label}** · "
            f"**{history.get('count', 0)}** snapshots collectés sur les **{history_hours}** dernières heures."
        )
        points = history.get("points", [])
        if points:
            hist_df = pd.DataFrame(points)
            hist_df["snapshot_ts"] = pd.to_datetime(hist_df["snapshot_ts"])

            h1, h2 = st.columns(2)
            with h1:
                fig_avg_bat = px.area(
                    hist_df,
                    x="snapshot_ts",
                    y="avg_battery_percent",
                    markers=True,
                    title="Évolution de la batterie moyenne (%)",
                    labels={"snapshot_ts": "Horodatage", "avg_battery_percent": "Batterie moyenne (%)"},
                )
                fig_avg_bat.update_traces(
                    line_color="#38BDF8",
                    fillcolor="rgba(56, 189, 248, 0.18)",
                )
                fig_avg_bat.update_layout(yaxis_range=[0, 100])
                st.plotly_chart(_apply_plotly_theme(fig_avg_bat), use_container_width=True)

            with h2:
                fig_crit = go.Figure()
                fig_crit.add_trace(
                    go.Scatter(
                        x=hist_df["snapshot_ts"],
                        y=hist_df["critical_battery_vehicles"],
                        mode="lines+markers",
                        name="Critiques (< 20 %)",
                        line={"color": BATTERY_COLORS["critical"], "width": 3},
                        fill="tozeroy",
                        fillcolor="rgba(239, 68, 68, 0.16)",
                    )
                )
                fig_crit.update_layout(
                    title="Évolution du nombre de véhicules critiques (< 20 %)",
                    xaxis_title="Horodatage",
                    yaxis_title="Véhicules critiques",
                )
                st.plotly_chart(_apply_plotly_theme(fig_crit), use_container_width=True)

            fig_fleet = go.Figure()
            fig_fleet.add_trace(
                go.Scatter(
                    x=hist_df["snapshot_ts"],
                    y=hist_df["total_vehicles"],
                    mode="lines+markers",
                    name="Total flotte",
                    line={"color": "#818CF8", "width": 2.5},
                )
            )
            fig_fleet.add_trace(
                go.Scatter(
                    x=hist_df["snapshot_ts"],
                    y=hist_df["available_vehicles"],
                    mode="lines+markers",
                    name="Disponibles (estimé)",
                    line={"color": "#22C55E", "width": 2.5},
                )
            )
            fig_fleet.update_layout(
                title="Évolution du volume de la flotte (Total vs Disponibles)",
                xaxis_title="Horodatage",
                yaxis_title="Nombre de véhicules",
            )
            st.plotly_chart(_apply_plotly_theme(fig_fleet, height=320), use_container_width=True)
        else:
            st.info(
                "Pas encore assez de snapshots historiques sur cette fenêtre. "
                "Le pipeline ETL collecte un nouveau snapshot toutes les 5 minutes."
            )

    if auto_refresh:
        st.markdown("<meta http-equiv='refresh' content='60'>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()
