"""Focused charts with stable units, gaps, and benchmarks."""

import plotly.graph_objects as go

COLORS = ["#19786c", "#785ac2", "#c04b51", "#b08520", "#4d819f", "#747b80"]


def style(fig, height=340, percent=False):
    fig.update_layout(
        template="plotly_white",
        height=height,
        margin={"l": 8, "r": 16, "t": 18, "b": 12},
        font={"family": "Arial", "size": 13, "color": "#303d3c"},
        legend={"orientation": "h", "y": -0.18},
        hovermode="x unified",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(gridcolor="#e6ece9", zerolinecolor="#b8c6c0")
    if percent:
        fig.update_yaxes(tickformat=".0%")
    return fig


def clocks_figure(clocks):
    fig = go.Figure()
    order = [
        "Equity",
        "Capital formation",
        "Credit",
        "Industrial investment",
        "Operating earnings",
        "Macro transmission",
    ]
    for name in order:
        row = clocks[name]
        stage = row["stage"]
        value = int(stage[1:]) if stage != "unknown" else -1
        fig.add_trace(
            go.Scatter(
                x=[value],
                y=[name],
                mode="markers+text",
                text=[stage if value >= 0 else "Unknown"],
                textposition="middle right",
                marker={"size": 16, "color": "#c04b51" if value >= 4 else "#19786c" if value >= 0 else "#a0aaa5"},
                customdata=[row["basis"]],
                hovertemplate="%{y}: %{text}<br>%{customdata}<extra></extra>",
                showlegend=False,
            )
        )
    fig.update_xaxes(
        range=[-1.8, 9],
        tickvals=[-1, 4, 8],
        ticktext=["Unknown", "Fracture", "Repair"],
        tickfont={"size": 10},
    )
    fig.update_yaxes(autorange="reversed")
    return style(fig, 310)


def return_paths(prices, tickers, *, sessions=126, drawdown=False):
    fig = go.Figure()
    panel = prices.reindex(columns=tickers).tail(sessions)
    if drawdown:
        panel = prices.reindex(columns=tickers).div(prices.reindex(columns=tickers).cummax()).sub(1).tail(sessions)
    else:
        panel = panel.div(panel.iloc[0]).sub(1)
    for color, ticker in zip(COLORS, panel.columns):
        fig.add_trace(
            go.Scatter(
                x=panel.index,
                y=panel[ticker],
                name=ticker,
                connectgaps=False,
                line={"color": color, "width": 2},
                hovertemplate="%{y:.1%}<extra>%{fullData.name}</extra>",
            )
        )
    return style(fig, percent=True)


def damage_figure(securities):
    rows = sorted([r for r in securities if r["drawdown_252"] is not None], key=lambda r: r["drawdown_252"])
    fig = go.Figure(
        go.Bar(
            x=[r["drawdown_252"] for r in rows],
            y=[r["ticker"] for r in rows],
            orientation="h",
            marker_color=[
                "#c04b51" if r["drawdown_252"] <= -0.2 else "#b08520" if r["drawdown_252"] <= -0.1 else "#19786c"
                for r in rows
            ],
            customdata=[r["layer"] for r in rows],
            hovertemplate="%{y}: %{x:.1%}<br>%{customdata}<extra></extra>",
        )
    )
    style(fig, max(330, len(rows) * 25))
    fig.update_xaxes(tickformat=".0%", title="Loss from trailing one-year closing high")
    fig.update_yaxes(autorange="reversed")
    return fig


def analog_figure(analogs):
    rows = analogs.get("matches", [])
    fig = go.Figure()
    for field, name, color in (
        ("return", "Subsequent return", "#19786c"),
        ("additional_drawdown", "Worst loss from comparison close", "#c04b51"),
    ):
        fig.add_trace(
            go.Bar(x=[r["episode"] for r in rows], y=[r["outcome"][field] for r in rows], name=name, marker_color=color)
        )
    return style(fig, 380, True)
