"""Figura 2: PERT del tram restant (T19–T8)."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT = Path(__file__).resolve().parent / "figura2_pert.png"

NODES = {
    "T19": (0.12, 0.55, "T19 MCP/RBAC\n32 h · crític"),
    "T21": (0.38, 0.55, "T21 Eina\n24 h · crític"),
    "T20": (0.38, 0.18, "T20 Correu\n26 h · H=22"),
    "T22": (0.62, 0.72, "T22 Avaluació\n24 h · crític"),
    "T23": (0.62, 0.38, "T23 Dureciment\n22 h · H=2"),
    "T7c": (0.80, 0.55, "T7c Memòria\n28 h · crític"),
    "T8": (1.00, 0.55, "T8 Defensa\n28 h · crític"),
}

EDGES = [
    ("T19", "T21", True),
    ("T19", "T20", False),
    ("T21", "T22", True),
    ("T21", "T23", False),
    ("T22", "T7c", True),
    ("T23", "T7c", False),
    ("T20", "T7c", False),
    ("T7c", "T8", True),
]


def main() -> Path:
    fig, ax = plt.subplots(figsize=(11.2, 4.8), dpi=160)
    ax.set_xlim(0, 1.08)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.set_title(
        "Figura 2. PERT del tram restant (des del 21/10/2026) · 540 h",
        fontsize=11,
        pad=8,
    )

    for src, dst, crit in EDGES:
        x1, y1, _ = NODES[src]
        x2, y2, _ = NODES[dst]
        ax.add_patch(
            FancyArrowPatch(
                (x1 + 0.06, y1),
                (x2 - 0.06, y2),
                arrowstyle="-|>",
                mutation_scale=12,
                linewidth=1.8 if crit else 1.1,
                color="#C0392B" if crit else "#7F8C8D",
                connectionstyle="arc3,rad=0.0",
            )
        )

    for key, (x, y, label) in NODES.items():
        crit = key in {"T19", "T21", "T22", "T7c", "T8"}
        box = FancyBboxPatch(
            (x - 0.075, y - 0.09),
            0.15,
            0.18,
            boxstyle="round,pad=0.01,rounding_size=0.02",
            linewidth=1.4,
            edgecolor="#C0392B" if crit else "#2C3E50",
            facecolor="#FDEDEC" if crit else "#EBF5FB",
        )
        ax.add_patch(box)
        ax.text(x, y, label, ha="center", va="center", fontsize=7.5)

    ax.text(
        0.02,
        0.95,
        "Vermell = camí crític (136 h). T20 holgura 22 h · T23 holgura 2 h.",
        fontsize=8,
        color="#5D6D7E",
    )
    fig.tight_layout()
    fig.savefig(OUT, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return OUT


if __name__ == "__main__":
    print(main())
