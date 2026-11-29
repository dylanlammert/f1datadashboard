"""Matplotlib outlook for the interactive race scenario simulator."""

from matplotlib.figure import Figure

from graphs.themes import ACCENT, BACKGROUND, GRID_LINE, MUTED_TEXT, TEXT


def build_live_race_outlook_figure(frame):
    """Compare recorded running position with baseline and scenario forecasts."""
    if frame is None or frame.empty:
        raise ValueError("No drivers to display")
    ordered = frame.sort_values("current_position")
    n = len(ordered)
    fig = Figure(figsize=(10, max(5, 0.33 * n + 2.4)), facecolor=BACKGROUND)
    ax = fig.add_subplot(111, facecolor=BACKGROUND)
    y = list(range(n))
    now = ordered["current_position"].tolist()
    base = ordered["baseline_position"].tolist()
    scen = ordered["scenario_position"].tolist()
    for i in range(n):
        ax.plot([min(now[i], base[i], scen[i]), max(now[i], base[i], scen[i])],
                [i, i], color=GRID_LINE, linewidth=2.5, zorder=0)
    ax.scatter(now, y, c=MUTED_TEXT, marker="o", s=27, label="Now", zorder=2)
    ax.scatter(base, y, facecolors="none", edgecolors="#E4B556", marker="s",
               s=55, linewidths=1.4, label="Baseline finish", zorder=3)
    ax.scatter(scen, y, color=ACCENT, marker="D", s=55,
               label="Scenario finish", zorder=4)
    ax.set_yticks(y)
    ax.set_yticklabels(ordered["driver"].tolist())
    ax.invert_yaxis()
    ax.set_xlim(0.5, max(n, max(now), max(base), max(scen)) + 0.5)
    ax.set_xticks(range(1, max(n, max(now), max(base), max(scen)) + 1, 2))
    ax.set_xlabel("Position (P1 is best)", color=TEXT)
    ax.set_title(
        f"Lap {frame.attrs.get('lap', '?')} outlook | "
        f"{frame.attrs.get('scenario_weather', 'Recorded')} conditions",
        color=TEXT, pad=14,
    )
    ax.tick_params(colors=MUTED_TEXT)
    ax.grid(axis="x", color=GRID_LINE, alpha=0.7)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_visible(False)
    handles, labels = ax.get_legend_handles_labels()
    legend = fig.legend(handles, labels, loc="upper center",
                        bbox_to_anchor=(0.5, 0.97),
                        frameon=False, ncol=3, fontsize=8)
    for text in legend.get_texts():
        text.set_color(TEXT)
    fig.subplots_adjust(left=0.11, right=0.98, top=0.83, bottom=0.10)
    return fig
