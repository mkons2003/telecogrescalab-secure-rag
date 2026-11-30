"""Figura 1: Gantt of the TFG for the GEP Lliurament 4 document (540 h)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

OUT = Path(__file__).resolve().parent / "figura1_gantt.png"

# Duration in working days at 4 h/day (ceil(hours/4)), kind, critical.
# 540 h = art. 24 FIB (18 ECTS × 30 h). T5/T7 are concurrent bars.
TASKS = [
    ("T9  Arquitectura (22 h)", datetime(2026, 6, 23), 6, "analisi", False),
    ("T11 Esquema (20 h)", datetime(2026, 7, 20), 5, "analisi", False),
    ("T10 Estat de l'art (20 h)", datetime(2026, 9, 1), 5, "analisi", False),
    ("T12 Infraestructura (16 h)", datetime(2026, 9, 1), 4, "constr", False),
    ("T1  Context i abast (16 h)", datetime(2026, 9, 8), 4, "gestio", False),
    ("T13 Drive (24 h)", datetime(2026, 9, 8), 6, "constr", False),
    ("T2  Planificació (12 h)", datetime(2026, 9, 14), 3, "gestio", False),
    ("T14 Extracció docs (22 h)", datetime(2026, 9, 16), 6, "constr", False),
    ("T15 Excel i DNI (16 h)", datetime(2026, 9, 24), 4, "constr", False),
    ("T16 Fragmentació (14 h)", datetime(2026, 9, 30), 4, "constr", False),
    ("T3  Pressupost (14 h)", datetime(2026, 9, 29), 4, "gestio", False),
    ("T17 Loader (22 h)", datetime(2026, 10, 6), 6, "constr", False),
    ("T4  Integració fita (24 h)", datetime(2026, 10, 5), 6, "gestio", False),
    ("T18 Híbrid i rerank (20 h)", datetime(2026, 10, 14), 5, "constr", True),
    ("T19 MCP i RBAC (32 h)", datetime(2026, 10, 21), 8, "constr", True),
    ("T21 Eina recuperació (24 h)", datetime(2026, 11, 2), 6, "constr", True),
    ("T23 Dureciment (22 h)", datetime(2026, 11, 10), 6, "constr", False),
    ("T22 Avaluació RAG (24 h)", datetime(2026, 11, 10), 6, "constr", True),
    ("T20 Correu (26 h)", datetime(2026, 11, 17), 7, "constr", False),
    ("T6  Fita de seguiment (12 h)", datetime(2026, 12, 1), 3, "gestio", False),
    ("T8  Defensa (28 h)", datetime(2027, 1, 19), 7, "gestio", True),
]

CONCURRENT = [
    ("T5  Seguiment (cicle)", datetime(2026, 9, 1), datetime(2027, 1, 16)),
    ("T7  Memòria (concurrent)", datetime(2026, 9, 1), datetime(2027, 1, 16)),
]

SPRINTS = [
    ("S0", datetime(2026, 6, 23), datetime(2026, 8, 31)),
    ("S1", datetime(2026, 9, 1), datetime(2026, 9, 14)),
    ("S2", datetime(2026, 9, 15), datetime(2026, 9, 28)),
    ("S3", datetime(2026, 9, 29), datetime(2026, 10, 12)),
    ("S4", datetime(2026, 10, 13), datetime(2026, 10, 26)),
    ("S5", datetime(2026, 10, 27), datetime(2026, 11, 9)),
    ("S6", datetime(2026, 11, 10), datetime(2026, 11, 23)),
    ("S7", datetime(2026, 11, 24), datetime(2026, 12, 7)),
    ("S8", datetime(2026, 12, 8), datetime(2026, 12, 21)),
    ("S9", datetime(2027, 1, 7), datetime(2027, 1, 16)),
    ("S10", datetime(2027, 1, 19), datetime(2027, 1, 28)),
]

COLORS = {
    "gestio": "#1F4E79",
    "analisi": "#2E75B6",
    "constr": "#548235",
    "crit": "#C45911",
    "concurrent": "#7F7F7F",
}


def _add_weekdays(start: datetime, days: int) -> datetime:
    current = start
    added = 0
    while added < days:
        current += timedelta(days=1)
        if current.weekday() < 5:
            added += 1
    return current


def render(path: Path = OUT) -> Path:
    labels = [name for name, *_ in reversed(CONCURRENT)] + [t[0] for t in reversed(TASKS)]
    n = len(labels)
    fig, ax = plt.subplots(figsize=(11.2, 8.4), dpi=180)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("#FAFBFC")

    t0 = datetime(2026, 6, 20)
    t1 = datetime(2027, 2, 2)

    for i, (name, start, end) in enumerate(SPRINTS):
        ax.axvspan(start, end, color="#E8EEF4" if i % 2 == 0 else "#F4F7FA", zorder=0)
        mid = start + (end - start) / 2
        ax.text(
            mdates.date2num(mid),
            n + 0.55,
            name,
            ha="center",
            va="bottom",
            fontsize=7.5,
            color="#5A6A7A",
            fontweight="bold",
            clip_on=False,
        )

    y = 0
    for name, start, end in reversed(CONCURRENT):
        ax.barh(
            y,
            mdates.date2num(end) - mdates.date2num(start),
            left=mdates.date2num(start),
            height=0.55,
            color=COLORS["concurrent"],
            alpha=0.35,
            edgecolor=COLORS["concurrent"],
            linewidth=0.6,
            hatch="////",
            zorder=2,
        )
        y += 1

    for name, start, days, kind, critical in reversed(TASKS):
        end = _add_weekdays(start, days)
        color = COLORS["crit"] if critical else COLORS[kind]
        ax.barh(
            y,
            mdates.date2num(end) - mdates.date2num(start),
            left=mdates.date2num(start),
            height=0.62,
            color=color,
            edgecolor="white",
            linewidth=0.4,
            zorder=3,
        )
        y += 1

    ax.set_yticks(range(n))
    ax.set_yticklabels(labels, fontsize=8)
    ax.set_xlim(mdates.date2num(t0), mdates.date2num(t1))
    ax.set_ylim(-0.7, n + 0.35)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    ax.tick_params(axis="x", labelsize=8)
    ax.grid(axis="x", linestyle=":", linewidth=0.5, color="#C5CDD6", zorder=1)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#D0D7DE")
    ax.spines["bottom"].set_color("#D0D7DE")

    ax.set_title(
        "Figura 1. Diagrama de Gantt del TFG  ·  540 h (art. 24 FIB)  ·  4 h/dia laborable",
        loc="left",
        fontsize=11,
        fontweight="bold",
        color="#1A1A1A",
        pad=16,
    )

    legend = [
        Patch(facecolor=COLORS["gestio"], label="Gestió"),
        Patch(facecolor=COLORS["analisi"], label="Anàlisi"),
        Patch(facecolor=COLORS["constr"], label="Construcció"),
        Patch(facecolor=COLORS["crit"], label="Camí crític"),
        Patch(
            facecolor=COLORS["concurrent"],
            alpha=0.35,
            hatch="////",
            edgecolor=COLORS["concurrent"],
            label="T5 / T7 concurrent",
        ),
    ]
    ax.legend(
        handles=legend,
        loc="lower right",
        frameon=True,
        fontsize=8,
        ncol=5,
        bbox_to_anchor=(1.0, -0.14),
        framealpha=0.95,
    )
    fig.text(
        0.01,
        -0.02,
        "Elaboració pròpia. Les barres de T5 i T7 s'activen de manera intermitent al llarg del període lectiu.",
        fontsize=7.5,
        color="#5A6A7A",
        style="italic",
    )
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


if __name__ == "__main__":
    print(render())
