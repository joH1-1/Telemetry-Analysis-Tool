"""
---F1 Pitwall Dashboard---
Real-time telemetry analysis including tyre degradation, track evolution, lap-by-lap driver comparison.
Uses FastF1 to pull official F1 session data.
"""

import warnings
warnings.filterwarnings("ignore")

import fastf1
import fastf1.plotting
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import dash
from dash import dcc, html, Input, Output, State, callback_context
import dash_bootstrap_components as dbc
import os

#Cache
CACHE_DIR = os.path.expanduser("~/.f1_cache")
os.makedirs(CACHE_DIR, exist_ok=True)
fastf1.Cache.enable_cache(CACHE_DIR)

#Colour palette (dark pitwall theme)
THEME = {
    "bg":        "#0a0a0f",
    "panel":     "#12121a",
    "border":    "#1e1e2e",
    "accent":    "#e10600",   #F1 red
    "accent2":   "#00d2ff",   #Telemetry blue
    "text":      "#f0f0f5",
    "muted":     "#6e6e88",
    "soft":      "#1a1a2e",
    "grid":      "#1e1e2e",
    "yellow":    "#ffd700",
    "green":     "#39ff14",
    "orange":    "#ff6b35",
}

TYRE_COLOURS = {
    "SOFT":    "#e8002d",
    "MEDIUM":  "#ffd700",
    "HARD":    "#f5f5f5",
    "INTER":   "#43b02a",
    "WET":     "#0067ff",
    "UNKNOWN": "#888888",
}

DRIVER_PALETTE = [
    "#e10600","#00d2ff","#ffd700","#39ff14","#ff6b35",
    "#b44fde","#ff00ff","#00ffcc","#ff9500","#4fc3f7",
]

#FastF1 helpers

def get_session(year: int, gp: str, session_type: str):
    try:
        session = fastf1.get_session(year, gp, session_type)
        session.load(telemetry=True, laps=True, weather=True)
        return session, None
    except Exception as e:
        return None, str(e)


def session_to_options(session):
    #Return driver dropdown options from a loaded session
    drivers = sorted(session.drivers)
    opts = []
    for d in drivers:
        try:
            info = session.get_driver(d)
            abbr = info["Abbreviation"]
            name = info.get("FullName", abbr)
            opts.append({"label": f"{abbr} – {name}", "value": abbr})
        except Exception:
            opts.append({"label": d, "value": d})
    return opts


#Plot builders

def plot_tyre_degradation(session, drivers):
    #Lap time vs lap coloured by tyre compound per driver
    fig = go.Figure()

    for idx, drv in enumerate(drivers):
        colour = DRIVER_PALETTE[idx % len(DRIVER_PALETTE)]
        try:
            laps = session.laps.pick_drivers(drv).pick_quicklaps()
            if laps.empty:
                continue
            laps = laps.copy()
            laps["LapTimeSec"] = laps["LapTime"].dt.total_seconds()
            laps["Stint"] = laps["Stint"].fillna(0).astype(int)
            laps["Compound"] = laps["Compound"].fillna("UNKNOWN").str.upper()

            for compound, grp in laps.groupby("Compound"):
                c = TYRE_COLOURS.get(compound, "#888")
                fig.add_trace(go.Scatter(
                    x=grp["LapNumber"],
                    y=grp["LapTimeSec"],
                    mode="markers+lines",
                    name=f"{drv} – {compound}",
                    marker=dict(color=c, size=8, line=dict(color=colour, width=1.5), symbol="circle"),
                    line=dict(color=colour, width=1.5, dash="solid"),
                    hovertemplate=(
                        f"<b>{drv}</b><br>"
                        "Lap %{x}<br>"
                        "Time %{y:.3f}s<br>"
                        f"Tyre: {compound}<extra></extra>"
                    ),
                ))
        except Exception:
            continue

    fig.update_layout(**_dark_layout(
        title="TYRE DEGRADATION  •  Lap time per compound",
        xaxis_title="LAP", yaxis_title="LAP TIME (s)"
    ))
    return fig


def plot_track_evolution(session, drivers):
    #Fastest lap time progression over the session (rolling)
    fig = go.Figure()
    all_laps = []

    for idx, drv in enumerate(drivers):
        colour = DRIVER_PALETTE[idx % len(DRIVER_PALETTE)]
        try:
            laps = session.laps.pick_drivers(drv).pick_quicklaps().copy()
            if laps.empty:
                continue
            laps["LapTimeSec"] = laps["LapTime"].dt.total_seconds()
            laps["Driver"] = drv
            laps["Colour"] = colour
            all_laps.append(laps)

            #Rolling best lap
            laps_sorted = laps.sort_values("LapNumber")
            laps_sorted["BestSoFar"] = laps_sorted["LapTimeSec"].cummin()
            fig.add_trace(go.Scatter(
                x=laps_sorted["LapNumber"],
                y=laps_sorted["BestSoFar"],
                mode="lines",
                name=f"{drv} – best",
                line=dict(color=colour, width=2, dash="dot"),
                hovertemplate=f"<b>{drv}</b><br>Lap %{{x}}<br>Best: %{{y:.3f}}s<extra></extra>",
            ))
            #Actual pace
            fig.add_trace(go.Scatter(
                x=laps_sorted["LapNumber"],
                y=laps_sorted["LapTimeSec"].rolling(3, min_periods=1).mean(),
                mode="lines",
                name=f"{drv} – 3-lap avg",
                line=dict(color=colour, width=1.5),
                hovertemplate=f"<b>{drv}</b><br>Lap %{{x}}<br>3-lap avg: %{{y:.3f}}s<extra></extra>",
            ))
        except Exception:
            continue

    fig.update_layout(**_dark_layout(
        title="TRACK EVOLUTION  •  Rolling pace & best lap",
        xaxis_title="LAP", yaxis_title="LAP TIME (s)"
    ))
    return fig


def plot_lap_comparison(session, drivers):
    #Head-to-head lap delta (relative to fastest lap)
    fig = go.Figure()
    fastest_ref = None

    driver_laps = {}
    for drv in drivers:
        try:
            laps = session.laps.pick_drivers(drv).pick_quicklaps().copy()
            if laps.empty:
                continue
            laps["LapTimeSec"] = laps["LapTime"].dt.total_seconds()
            driver_laps[drv] = laps.set_index("LapNumber")["LapTimeSec"]
        except Exception:
            continue

    if not driver_laps:
        return _empty_fig("No lap data available")

    #Reference - overall fastest lap across selected drivers
    all_times = pd.concat(driver_laps.values())
    fastest_ref = all_times.min()

    for idx, (drv, times) in enumerate(driver_laps.items()):
        colour = DRIVER_PALETTE[idx % len(DRIVER_PALETTE)]
        delta = times - fastest_ref
        fig.add_trace(go.Bar(
            x=times.index,
            y=delta.values,
            name=drv,
            marker_color=colour,
            opacity=0.85,
            hovertemplate=(
                f"<b>{drv}</b><br>"
                "Lap %{x}<br>"
                "Δ %{y:+.3f}s vs fastest<extra></extra>"
            ),
        ))

    fig.update_layout(**_dark_layout(
        title="LAP COMPARISON  •  Delta to fastest lap",
        xaxis_title="LAP", yaxis_title="Δ TIME (s)",
        barmode="group"
    ))
    return fig


def plot_telemetry_overlay(session, drivers, lap_number):
    #Speed trace overlay for a specific lap
    fig = make_subplots(
        rows=3, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        subplot_titles=["SPEED  (km/h)", "THROTTLE  (%)", "BRAKE"],
    )

    for idx, drv in enumerate(drivers):
        colour = DRIVER_PALETTE[idx % len(DRIVER_PALETTE)]
        try:
            lap = session.laps.pick_drivers(drv).pick_laps(lap_number)
            if lap.empty:
                continue
            tel = lap.iloc[0].get_telemetry().add_distance()
            if tel.empty:
                continue

            fig.add_trace(go.Scatter(
                x=tel["Distance"], y=tel["Speed"],
                mode="lines", name=drv, line=dict(color=colour, width=1.8),
                legendgroup=drv,
                hovertemplate=f"<b>{drv}</b><br>%{{x:.0f}}m — %{{y:.0f}} km/h<extra></extra>",
            ), row=1, col=1)

            fig.add_trace(go.Scatter(
                x=tel["Distance"], y=tel["Throttle"],
                mode="lines", name=drv, line=dict(color=colour, width=1.5),
                legendgroup=drv, showlegend=False,
            ), row=2, col=1)

            # Brake: bool or 0-1 float
            brake = tel["Brake"].astype(float) * 100
            fig.add_trace(go.Scatter(
                x=tel["Distance"], y=brake,
                mode="lines", name=drv, line=dict(color=colour, width=1.5),
                legendgroup=drv, showlegend=False,
            ), row=3, col=1)
        except Exception:
            continue

    layout = _dark_layout(title=f"TELEMETRY OVERLAY  •  Lap {lap_number}", xaxis_title="DISTANCE (m)", yaxis_title="")
    layout.pop("xaxis_title", None)
    layout.pop("yaxis_title", None)
    fig.update_layout(**layout)
    for i in range(1, 4):
        fig.update_xaxes(gridcolor=THEME["grid"], showgrid=True, row=i, col=1)
        fig.update_yaxes(gridcolor=THEME["grid"], showgrid=True, row=i, col=1)
    fig.update_xaxes(title_text="DISTANCE (m)", row=3, col=1)
    return fig


def plot_stint_summary(session, drivers):
    #Gantt-style stint overview coloured by tyre compound
    rows = []
    for drv in drivers:
        try:
            laps = session.laps.pick_drivers(drv).copy()
            laps["Compound"] = laps["Compound"].fillna("UNKNOWN").str.upper()
            for _, g in laps.groupby("Stint"):
                rows.append({
                    "Driver": drv,
                    "Start": g["LapNumber"].min(),
                    "End":   g["LapNumber"].max(),
                    "Compound": g["Compound"].iloc[0],
                    "Laps": len(g),
                })
        except Exception:
            continue

    if not rows:
        return _empty_fig("No stint data")

    df = pd.DataFrame(rows)
    fig = go.Figure()
    for _, row in df.iterrows():
        c = TYRE_COLOURS.get(row["Compound"], "#888")
        fig.add_trace(go.Bar(
            x=[row["End"] - row["Start"] + 1],
            base=[row["Start"]],
            y=[row["Driver"]],
            orientation="h",
            marker_color=c,
            marker_line=dict(color=THEME["bg"], width=1.5),
            name=row["Compound"],
            hovertemplate=(
                f"<b>{row['Driver']}</b><br>"
                f"Compound: {row['Compound']}<br>"
                f"Laps {row['Start']}–{row['End']} ({row['Laps']} laps)<extra></extra>"
            ),
            showlegend=False,
        ))

    #Legend patches
    for comp, col in TYRE_COLOURS.items():
        fig.add_trace(go.Bar(x=[0], y=[""], orientation="h", marker_color=col, name=comp, showlegend=True))

    fig.update_layout(**_dark_layout(title="STINT OVERVIEW  •  Tyre strategy", xaxis_title="LAP", yaxis_title="DRIVER"))
    return fig


#Layout helpers

def _dark_layout(title="", xaxis_title="", yaxis_title="", **kwargs):
    base = dict(
        title=dict(text=title, font=dict(
            family="'Rajdhani', 'Orbitron', monospace",
            size=14, color=THEME["accent"]
        )),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=THEME["soft"],
        font=dict(family="'Rajdhani', monospace", color=THEME["text"], size=12),
        xaxis=dict(
            title=xaxis_title, gridcolor=THEME["grid"],
            showgrid=True, color=THEME["muted"],
            title_font=dict(color=THEME["muted"]),
        ),
        yaxis=dict(
            title=yaxis_title, gridcolor=THEME["grid"],
            showgrid=True, color=THEME["muted"],
            title_font=dict(color=THEME["muted"]),
        ),
        legend=dict(
            bgcolor="rgba(0,0,0,0.4)", bordercolor=THEME["border"],
            borderwidth=1, font=dict(size=11),
        ),
        margin=dict(l=50, r=20, t=50, b=50),
        hovermode="x unified",
    )
    base.update(kwargs)
    return base


def _empty_fig(msg="No data loaded"):
    fig = go.Figure()
    fig.add_annotation(
        text=msg, xref="paper", yref="paper",
        x=0.5, y=0.5, showarrow=False,
        font=dict(size=18, color=THEME["muted"], family="Rajdhani, monospace"),
    )
    fig.update_layout(**_dark_layout())
    return fig


#Dash app

app = dash.Dash(
    __name__,
    external_stylesheets=[
        dbc.themes.CYBORG,
        "https://fonts.googleapis.com/css2?family=Orbitron:wght@400;600;800&family=Rajdhani:wght@400;500;600&display=swap",
    ],
    suppress_callback_exceptions=True,
    title="F1 PITWALL",
)


#Layout
app.layout = html.Div([
    #Header
    html.Div([
        dbc.Row([
            dbc.Col([
                html.Div("F1 PITWALL", className="logo"),
                html.Div("TELEMETRY ANALYSIS DASHBOARD", className="sub"),
            ], width="auto"),
            dbc.Col([
                html.Div(id="session-status", className="status-ok",
                         style={"textAlign":"right","marginTop":"10px"}),
            ]),
        ], align="center"),
    ], className="pitwall-header"),

    dbc.Container(fluid=True, style={"padding":"16px"}, children=[

        dbc.Row([
            #Sidebar
            dbc.Col(width=3, children=[
                html.Div([
                    html.Div("SESSION SELECT", className="panel-title"),
                    html.Label("YEAR", style={"fontSize":"10px","color":THEME["muted"],"letterSpacing":"2px"}),
                    dcc.Dropdown(
                        id="year-dd",
                        options=[{"label":str(y),"value":y} for y in range(2025, 2017, -1)],
                        value=2024,
                        clearable=False,
                        style={"marginBottom":"10px"},
                    ),

                    html.Label("GRAND PRIX", style={"fontSize":"10px","color":THEME["muted"],"letterSpacing":"2px"}),
                    dcc.Input(
                        id="gp-input", type="text",
                        value="Monza", debounce=True,
                        placeholder="e.g. Monaco, Silverstone",
                        style={
                            "width":"100%","background":THEME["soft"],
                            "border":f"1px solid {THEME['border']}",
                            "color":THEME["text"],"padding":"6px 10px",
                            "fontFamily":"Rajdhani,monospace","fontSize":"13px",
                            "marginBottom":"10px","borderRadius":"3px",
                        },
                    ),

                    html.Label("SESSION TYPE", style={"fontSize":"10px","color":THEME["muted"],"letterSpacing":"2px"}),
                    dcc.Dropdown(
                        id="session-dd",
                        options=[
                            {"label":"RACE", "value":"R"},
                            {"label":"QUALIFYING", "value":"Q"},
                            {"label":"SPRINT", "value":"S"},
                            {"label":"PRACTICE 1", "value":"FP1"},
                            {"label":"PRACTICE 2", "value":"FP2"},
                            {"label":"PRACTICE 3", "value":"FP3"},
                        ],
                        value="R", clearable=False,
                        style={"marginBottom":"14px"},
                    ),

                    dbc.Button(
                        "▶  LOAD SESSION", id="load-btn", color="danger",
                        style={"width":"100%","fontFamily":"Orbitron,monospace", "fontSize":"11px","letterSpacing":"2px","fontWeight":"600",},
                    ),
                    html.Div(id="load-msg", style={"marginTop":"8px","fontSize":"11px"}),
                    dcc.Loading(html.Div(id="load-spinner"), type="circle", color=THEME["accent"]),
                ], className="panel"),
                html.Div([
                    html.Div("DRIVERS", className="panel-title"),
                    dcc.Dropdown(
                        id="driver-dd",
                        multi=True, placeholder="Select drivers…",
                        style={"marginBottom":"8px"},
                    ),
                    dbc.Button(
                        "ALL DRIVERS", id="all-drivers-btn",
                        size="sm", color="secondary", outline=True,
                        style={"width":"100%","fontSize":"10px","letterSpacing":"2px",
                               "fontFamily":"Orbitron,monospace"},
                    ),
                ], className="panel"),

                html.Div([
                    html.Div("TELEMETRY LAP", className="panel-title"),
                    html.Label("LAP #", style={"fontSize":"10px","color":THEME["muted"]}),
                    dcc.Input(
                        id="lap-input", type="number",
                        value=1, min=1, max=80, step=1,
                        style={
                            "width":"100%","background":THEME["soft"],
                            "border":f"1px solid {THEME['border']}",
                            "color":THEME["text"],"padding":"6px 10px",
                            "fontFamily":"Rajdhani,monospace","fontSize":"13px",
                            "borderRadius":"3px",
                        },
                    ),
                ], className="panel"),

                html.Div([
                    html.Div("SESSION STATS", className="panel-title"),
                    html.Div(id="stats-panel"),
                ], className="panel"),

            ]),

            #Main charts
            dbc.Col(width=9, children=[
                dbc.Tabs(id="main-tabs", active_tab="tab-degrade", children=[
                    dbc.Tab(label="TYRE DEG", tab_id="tab-degrade",
                            label_style={"fontFamily":"Orbitron,monospace","fontSize":"10px","letterSpacing":"2px"}),
                    dbc.Tab(label="TRACK EVO", tab_id="tab-evo",
                            label_style={"fontFamily":"Orbitron,monospace","fontSize":"10px","letterSpacing":"2px"}),
                    dbc.Tab(label="LAP COMPARE", tab_id="tab-compare",
                            label_style={"fontFamily":"Orbitron,monospace","fontSize":"10px","letterSpacing":"2px"}),
                    dbc.Tab(label="TELEMETRY", tab_id="tab-tel",
                            label_style={"fontFamily":"Orbitron,monospace","fontSize":"10px","letterSpacing":"2px"}),
                    dbc.Tab(label="STINT MAP", tab_id="tab-stint",
                            label_style={"fontFamily":"Orbitron,monospace","fontSize":"10px","letterSpacing":"2px"}),
                ], style={"borderBottom":f"1px solid {THEME['border']}","marginBottom":"12px"}),
                html.Div(id="tab-content"),
            ]),
        ]),
    ]),

    # Stores
    dcc.Store(id="session-store"),   # serialised session metadata
    dcc.Store(id="drivers-store"),   # list of all driver abbreviations
])


#Callbacks

#Global session holder (module-level, simple single-user server)
_SESSION_CACHE: dict = {}


@app.callback(
    Output("session-store", "data"),
    Output("drivers-store", "data"),
    Output("driver-dd", "options"),
    Output("driver-dd", "value"),
    Output("load-msg", "children"),
    Output("load-msg", "style"),
    Output("session-status", "children"),
    Output("stats-panel", "children"),
    Input("load-btn", "n_clicks"),
    State("year-dd", "value"),
    State("gp-input", "value"),
    State("session-dd", "value"),
    prevent_initial_call=True,
)
def load_session(n, year, gp, session_type):
    global _SESSION_CACHE
    key = f"{year}_{gp}_{session_type}"

    msg_style_ok = {"marginTop":"8px","fontSize":"11px","color":THEME["green"]}
    msg_style_err = {"marginTop":"8px","fontSize":"11px","color":THEME["accent"]}

    session, err = get_session(int(year), gp, session_type)
    if err:
        return (
            None, None, [], [],
            f"✗ {err}", msg_style_err,
            f"✗ {gp} {year} – NOT LOADED",
            html.Div("—", style={"color":THEME["muted"]}),
        )

    _SESSION_CACHE[key] = session
    opts = session_to_options(session)
    abbrs = [o["value"] for o in opts]

    #Stats
    total_laps = len(session.laps)
    n_drivers = len(abbrs)
    event_name = getattr(session.event, "EventName", gp)

    fastest = session.laps.pick_quicklaps()
    if not fastest.empty:
        fastest = fastest.sort_values("LapTime").iloc[0]
        f_drv = fastest["Driver"]
        f_time = fastest["LapTime"].total_seconds()
        f_str = f"{int(f_time//60)}:{f_time%60:06.3f}"
    else:
        f_drv, f_str = "—", "—"

    stats = html.Div([
        dbc.Row([
            dbc.Col(html.Div([html.Div(str(n_drivers), className="stat-val"),
                              html.Div("DRIVERS",       className="stat-lbl")],
                             className="stat-box"), width=6),
            dbc.Col(html.Div([html.Div(str(total_laps), className="stat-val"),
                              html.Div("TOTAL LAPS",    className="stat-lbl")],
                             className="stat-box"), width=6),
        ], className="mb-2"),
        html.Div([
            html.Div(f_str, className="stat-val"),
            html.Div(f"FASTEST  •  {f_drv}", className="stat-lbl"),
        ], className="stat-box"),
    ])

    meta = {"key": key, "year": year, "gp": gp, "session_type": session_type}
    return (
        meta, abbrs, opts, abbrs[:3],
        f"✓ {event_name} {year} — {session_type} loaded", msg_style_ok,
        f"✓ {event_name} {year}  |  {session_type}",
        stats,
    )


@app.callback(
    Output("driver-dd", "value", allow_duplicate=True),
    Input("all-drivers-btn", "n_clicks"),
    State("drivers-store", "data"),
    prevent_initial_call=True,
)
def select_all_drivers(n, drivers):
    return drivers or []


@app.callback(
    Output("tab-content", "children"),
    Input("main-tabs", "active_tab"),
    Input("driver-dd", "value"),
    Input("lap-input", "value"),
    State("session-store", "data"),
)
def render_tab(tab, drivers, lap_num, meta):
    if not meta or not drivers:
        return html.Div("← Load a session and select drivers to begin.",
                        style={"color":THEME["muted"],"padding":"40px","fontSize":"14px"})

    key = meta["key"]
    session = _SESSION_CACHE.get(key)
    if session is None:
        return html.Div("Session data not found — please reload.",
                        style={"color":THEME["accent"],"padding":"40px"})

    config = dict(displayModeBar=True, displaylogo=False,
                  modeBarButtonsToRemove=["select2d","lasso2d"])

    if tab == "tab-degrade":
        fig = plot_tyre_degradation(session, drivers)
    elif tab == "tab-evo":
        fig = plot_track_evolution(session, drivers)
    elif tab == "tab-compare":
        fig = plot_lap_comparison(session, drivers)
    elif tab == "tab-tel":
        fig = plot_telemetry_overlay(session, drivers, lap_num or 1)
    elif tab == "tab-stint":
        fig = plot_stint_summary(session, drivers)
    else:
        return html.Div()

    return dcc.Graph(
        figure=fig, config=config,
        style={"height":"72vh"},
    )


#Entry point

if __name__ == "__main__":
    print("\n" + "="*60)
    print("F1 PITWALL DASHBOARD")
    print("Open → http://127.0.0.1:8050")
    print("="*60 + "\n")
    app.run(debug=False, port=8050)
