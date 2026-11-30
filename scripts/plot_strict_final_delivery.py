"""Plot official feature outcomes and historic public verdicts on the same snapshots."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Patch, Rectangle


STYLE = {
    "fail": ("#f7e7e4", "#822f27", "Fail"),
    "abstain": ("#fbf0d9", "#734513", "Abstain"),
    "pass": ("#e1f0e9", "#195c49", "Pass"),
    "absent": ("#f0f2f4", "#4b535a", "No artifact"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay_dir", type=Path)
    args = parser.parse_args()
    root = args.replay_dir
    data = json.loads((root / "summary.json").read_text(encoding="utf-8"))
    try:
        font_manager.findfont("Times New Roman", fallback_to_default=False)
        font = "Times New Roman"
    except ValueError:
        font = "DejaVu Serif"
    plt.rcParams.update({"font.family": font, "svg.fonttype": "none", "pdf.fonttype": 42})
    n_runs = len(data["runs"])
    fig, ax = plt.subplots(figsize=(10.2, 3.0 + 0.67 * n_runs))
    fig.patch.set_facecolor("white")
    fig.subplots_adjust(left=0.14, right=0.98, top=0.77, bottom=0.24)
    fig.text(0.03, 0.94, "Strict Team delivery snapshots", size=21, weight="bold", va="top")
    fig.text(0.03, 0.864, "Official feature suites passed and archived public verdict", size=12, color="#394754")

    for i, run in enumerate(data["runs"]):
        rows = [r for r in data["candidates"] if r["run"] == run["run"]]
        submits = [r for r in rows if r["route"] == "final_submit"]
        terminal = next(r for r in rows if r["route"] == "final_collection")
        cells = [submits[0] if submits else None, submits[1:-1],
                 submits[-1] if len(submits) > 1 else None, terminal]
        for j, row in enumerate(cells):
            if isinstance(row, list):
                if len(row) > 1:
                    raise ValueError("Expand chart columns when an archive has multiple middle attempts")
                row = row[0] if row else None
            fill, ink, _ = STYLE[row["public_status"] if row else "absent"]
            ax.add_patch(Rectangle((j + 0.045, i + 0.06), 0.91, 0.88, facecolor=fill, edgecolor="white"))
            if row is None:
                ax.text(j + 0.5, i + 0.5, "—", ha="center", va="center", color=ink, size=13)
                continue
            suffix = f" · step {row['step']}" if row["step"] is not None else ""
            ax.text(j + 0.5, i + 0.34, f"{row['features_passed']}/{len(row['features'])} suites{suffix}",
                    ha="center", va="center", color=ink, weight="bold", size=11.5)
            by_case = "  /  ".join(
                f"{s['cases_passed']}/{s['cases_executed']}" if s["cases_executed"]
                else "collection error" if s["suite_status"] == "collection_error" else "no case score"
                for s in row["scores"]
            )
            if all(s["suite_status"] == "collection_error" for s in row["scores"]):
                by_case = "both failed collection"
            ax.text(j + 0.5, i + 0.66, by_case, ha="center", va="center", color=ink, size=10.5)
    ax.set(xlim=(0, 4), ylim=(n_runs, 0))
    ax.set_xticks([0.5, 1.5, 2.5, 3.5], ["First / only submit", "Intermediate submit", "Last resubmit", "Terminal snapshot"])
    ax.xaxis.tick_top()
    task_names = ["–".join(part.upper() if part in {"ip", "url"} else part.title()
                           for part in row["task"].split("-")) for row in data["runs"]]
    ax.set_yticks([i + 0.5 for i in range(n_runs)], task_names)
    ax.tick_params(length=0, pad=6, labelsize=11)
    for spine in ax.spines.values():
        spine.set_visible(False)

    handles = [Patch(facecolor=STYLE[k][0], edgecolor=STYLE[k][1], label=STYLE[k][2])
               for k in ("fail", "abstain", "pass", "absent")]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.025, 0.12), ncols=4, frameon=False, fontsize=11)
    count = data["official_evaluations"]
    fig.text(0.03, 0.1, f"Source: five-task-selective-guard-v2 Strict trajectories and {count} offline CooperBench suite replays.",
             size=9.6, color="#394754")
    fig.text(0.03, 0.064, "Each cell lists the two official case counts in feature order. Collection errors have no case denominator.",
             size=9.6, color="#394754")
    fig.text(0.03, 0.028, "Terminal snapshots include automatic collection; a duplicate submit SHA is replayed only once.",
             size=9.6, color="#394754")
    for extension in ("svg", "pdf", "png"):
        fig.savefig(root / f"score-changes.{extension}", dpi=260, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
