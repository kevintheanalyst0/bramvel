"""Shared visual theme for ad-hoc charts. Import before plotting.

Matches docs/governance/design-system.md. Do not hardcode colors elsewhere.
"""

import matplotlib.pyplot as plt

PALETTE = ["#4F63E8", "#12B5A0", "#E8A33D", "#7C5CE0", "#1E8E3E", "#E8637A", "#F0688A"]

BG_PAGE = "#FFFFFF"
BG_CARD = "#FFFFFF"
BORDER = "#F0F0F2"
TEXT_PRIMARY = "#16181D"
TEXT_SECONDARY = "#6B7280"

POSITIVE = "#16A34A"
NEGATIVE = "#DC2626"
WARNING = "#B45309"


def apply_matplotlib_theme() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": BG_PAGE,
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
        }
    )


PLOTLY_TEMPLATE = {
    "layout": {
        "paper_bgcolor": BG_PAGE,
        "plot_bgcolor": BG_CARD,
        "font": {"color": TEXT_PRIMARY, "family": "Inter, sans-serif"},
        "colorway": PALETTE,
        "xaxis": {"gridcolor": BORDER, "linecolor": BORDER, "color": TEXT_SECONDARY},
        "yaxis": {"gridcolor": BORDER, "linecolor": BORDER, "color": TEXT_SECONDARY},
    }
}
