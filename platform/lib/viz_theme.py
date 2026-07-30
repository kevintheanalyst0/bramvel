"""Shared visual theme for ad-hoc charts. Import before plotting.

Matches docs/governance/design-system.md. Do not hardcode colors elsewhere.
"""

import matplotlib.pyplot as plt

PALETTE = ["#4C7EFF", "#2FBF9E", "#F0A24B", "#8B7CF0", "#3ECF8E", "#6C7AE0", "#F0688A"]

BG_APP = "#0A0E1A"
BG_CARD = "#12172A"
BORDER = "#1D2436"
TEXT_PRIMARY = "#F2F4F9"
TEXT_SECONDARY = "#8891A6"

SUCCESS = "#34D399"
DANGER = "#F87171"
WARNING = "#FBBF24"


def apply_matplotlib_theme() -> None:
    plt.rcParams.update({
        "figure.facecolor": BG_APP,
        "axes.facecolor": BG_CARD,
        "axes.edgecolor": BORDER,
        "axes.labelcolor": TEXT_SECONDARY,
        "text.color": TEXT_PRIMARY,
        "xtick.color": TEXT_SECONDARY,
        "ytick.color": TEXT_SECONDARY,
        "grid.color": BORDER,
        "axes.prop_cycle": plt.cycler(color=PALETTE),
        "font.family": "sans-serif",
        "font.sans-serif": ["Inter", "DejaVu Sans"],
    })


PLOTLY_TEMPLATE = {
    "layout": {
        "paper_bgcolor": BG_APP,
        "plot_bgcolor": BG_CARD,
        "font": {"color": TEXT_PRIMARY, "family": "Inter, sans-serif"},
        "colorway": PALETTE,
        "xaxis": {"gridcolor": BORDER, "linecolor": BORDER, "color": TEXT_SECONDARY},
        "yaxis": {"gridcolor": BORDER, "linecolor": BORDER, "color": TEXT_SECONDARY},
    }
}
