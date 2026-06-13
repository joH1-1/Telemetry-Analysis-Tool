# F1 Pitwall Dashboard
A dark-themed, real-time F1 telemetry analysis dashboard built with **FastF1**, **Dash**, and **Plotly**.

## Features
| Tab | What it shows |
|-----|--------------|
| **TYRE DEG** | Lap time vs lap number coloured by tyre compound — visualises degradation per stint |
| **TRACK EVO** | Rolling 3-lap average + cumulative best lap — shows how the track rubbers in |
| **LAP COMPARE** | Head-to-head bar chart — delta of every lap vs the session's fastest lap |
| **TELEMETRY** | Speed / throttle / brake traces overlaid for all selected drivers on a chosen lap |
| **STINT MAP** | Gantt-style strategy chart — which tyre on which laps for every driver |

## Requirements
```
python >= 3.9
fastf1
dash
dash-bootstrap-components
plotly
pandas
numpy
```

Install everything at once:

```bash
pip install fastf1 dash dash-bootstrap-components plotly pandas numpy
```

## Run
```bash
python app.py
```

Then open **http://127.0.0.1:8050** in your browser.

## Usage
1. **Select a year** from the dropdown (2018 – 2025).
2. **Type a Grand Prix name** — use official names like `Monza`, `Monaco`, `Silverstone`, `Bahrain`, `Spa`, `Suzuka`, etc.
3. **Pick session type** — Race (R), Qualifying (Q), Sprint (S), or a Practice session.
4. Click **LOAD SESSION** — FastF1 downloads and caches the data (~10–60 s first time).
5. **Select drivers** from the multi-select list (defaults to first 3), or click **ALL DRIVERS**.
6. Switch tabs to explore different analyses.
7. For the **TELEMETRY** tab, set the **LAP #** in the sidebar.

## Notes
- Data is cached in `~/.f1_cache` so repeat loads are instant.
- FastF1 pulls official FIA timing data; the earliest complete data is from 2018.
- Some sessions (pre-2023 sprints, certain practice sessions) may have limited telemetry.
- The dashboard is single-user by design. For multi-user deployment wrap with a proper session store.

## Tyre colour legend

| Compound | Colour |
|----------|--------|
| SOFT     | 🔴 Red |
| MEDIUM   | 🟡 Yellow |
| HARD     | ⚪ White |
| INTER    | 🟢 Green |
| WET      | 🔵 Blue |
