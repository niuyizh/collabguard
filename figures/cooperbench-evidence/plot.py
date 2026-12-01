"""Rebuild CooperBench evidence figures and source data without model calls."""
import argparse
from collections import Counter
import csv
import difflib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import textwrap

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import PercentFormatter
import numpy as np

LAB = Path(__file__).resolve().parents[2]
OUT = LAB / "figures/cooperbench-evidence"
OLD = LAB / "results/online/initial-single-vs-team"
NEW = LAB / "results/online/five-task-selective-guard-v2"
MAIN_GROUPS = (
    LAB / "results/online/five-task-selective-guard-v2",
    LAB / "results/online/five-task-selective-guard-v2-r2",
    LAB / "results/online/five-task-selective-guard-v2-r3",
)
FONT = "Times New Roman" if any(f.name == "Times New Roman" for f in font_manager.fontManager.ttflist) else "DejaVu Serif"
COLORS = {"Single": "#516377", "Multi": "#136f70", "Baseline": "#516377", "Strict": "#126b71",
          "Selective": "#ac552e", "Blue": "#275c80", "Gray": "#747681", "Red": "#98452d"}
INK = "#203047"
plt.rcParams.update({"font.family": FONT, "font.size": 12, "figure.facecolor": "white", "axes.facecolor": "white",
                    "text.color": INK, "axes.labelcolor": INK, "axes.spines.top": False,
                    "axes.spines.right": False, "axes.edgecolor": "#cad0d6", "svg.fonttype": "none",
                    "pdf.fonttype": 42, "xtick.color": INK, "ytick.color": INK})
INDEX = []


def read(path):
    return json.loads(path.read_bytes())


def src(path):
    return path.relative_to(LAB).as_posix()


def trace(run):
    path = NEW / run / "generation/artifacts/trajectory.jsonl"
    return path, {event["step"]: event for event in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def export(stem, title, fig, rows, sources, method, note, extra=None):
    INDEX.append((stem, title, sources, method))
    flat = []
    for row in rows:
        flat.append({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in row.items()})
    with (OUT / f"{stem}.csv").open("w", newline="", encoding="utf-8") as stream:
        keys = list(dict.fromkeys(k for row in flat for k in row))
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        writer.writerows(flat)
    (OUT / f"{stem}.json").write_text(json.dumps({
        "title": title, "sources": sources, "method": method, "font": FONT, "rows": rows, **(extra or {}),
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    fig.text(.055, .045, note, fontsize=9, color="#475569", linespacing=1.25)
    fig.canvas.draw()
    for ext in ("svg", "pdf", "png"):
        fig.savefig(OUT / f"{stem}.{ext}", dpi=300, facecolor="white")
    svg_path = OUT / f"{stem}.svg"
    svg_path.write_text("\n".join(line.rstrip() for line in svg_path.read_text(encoding="utf-8").splitlines()) + "\n",
                        encoding="utf-8")
    plt.close(fig)


def headings(fig, title, subtitle):
    fig.text(.055, .925, title, fontsize=23, weight="bold")
    fig.text(.055, .865, subtitle, fontsize=11, color="#475569")


def compare(stem, title, subtitle, rows, arms, metrics, sources, method, note):
    fig, ax = plt.subplots(figsize=(10, 5.55))
    fig.subplots_adjust(left=.12, right=.965, top=.76, bottom=.23)
    headings(fig, title, subtitle)
    x = np.arange(len(metrics))
    width = .69 / len(arms)
    for i, arm in enumerate(arms):
        vals = [next(row for row in rows if row["method"] == arm and row["metric"] == k) for k in metrics]
        containers = ax.bar(x+(i-(len(arms)-1)/2)*width, [v["percent"] for v in vals], width*.9,
                            color=COLORS[arm], label=arm, zorder=3)
        ax.bar_label(containers, labels=[f'{v["numerator"]}/{v["denominator"]}' for v in vals], padding=4, fontsize=11)
    ax.set(xticks=x, xticklabels=[v.replace(" ", "\n", 1) if v.startswith(("Both", "End-to-end")) else v
                                  for v in metrics], ylabel="Success rate", ylim=(0, 100))
    ax.yaxis.set_major_formatter(PercentFormatter(100))
    ax.grid(axis="y", alpha=.22)
    ax.legend(loc="upper left", frameon=False, ncols=len(arms))
    export(stem, title, fig, rows, sources, method, note)


def cards(stem, title, subtitle, rows, sources, method, note, extra=None):
    fig = plt.figure(figsize=(11, 2.15 + len(rows)*1.3))
    fig.text(.055, .94, title, fontsize=23, weight="bold")
    fig.text(.055, .885, subtitle, fontsize=12, color="#475569")
    ax = fig.add_axes([.055, .15, .9, .68])
    ax.set(xlim=(0, 1), ylim=(0, len(rows)))
    ax.axis("off")
    ax.plot([.125, .125], [.54, len(rows)-.38], color="#cbd4df", lw=2)
    for i, row in enumerate(rows):
        y = len(rows)-i-.42
        color = COLORS[row.get("color", "Blue")]
        ax.scatter(.125, y, s=96, color=color, zorder=3, edgecolor="white", linewidth=1)
        ax.text(.105, y, row["step_label"], ha="right", va="center", fontsize=11, weight="bold", color=color)
        ax.text(.16, y+.085, row["label"], va="center", fontsize=14, weight="bold")
        ax.text(.16, y-.125, "\n".join(textwrap.wrap(row["display"], 102)), va="top", fontsize=11.25,
                linespacing=1.25, color="#334155")
    export(stem, title, fig, rows, sources, method, note, extra)


def rates(rows, arm):
    group = [r for r in rows if r["method"] == arm]
    n = len(group)
    vals = [("Feature pass", sum(r["feature_pass"] for r in group), 2*n),
            ("Both features", sum(r["both"] for r in group), n),
            ("Valid delivery", sum(r["delivery"] for r in group), n),
            ("End-to-end success", sum(r["both"] and r["delivery"] for r in group), n)]
    return [{"method": arm, "metric": key, "numerator": k, "denominator": total, "percent": 100*k/total}
            for key, k, total in vals]


def prepare_data():
    old_summary = OLD / "summary.json"
    new_summary = NEW / "summary.json"
    initial = [{"method": "Single" if r["arm"] == "single" else "Multi", "task": r["task"],
                "feature_pass": sum(x is True for x in r["features"].values()), "both": r["both_features_passed"],
                "delivery": r["delivery_valid"], "tokens": r["tokens"]} for r in read(old_summary)["runs"]]
    current = [{"method": r["arm"].split("/")[-1].title(), "task": r["arm"].split("/")[0],
                "feature_pass": r["feature_pass"], "both": r["double_feature_pass"],
                "delivery": r["accepted"], "tokens": r["tokens"]} for r in read(new_summary)["arms"]]
    assert len(initial) == 30 and len(current) == 15
    metrics = ["Feature pass", "Both features", "Valid delivery", "End-to-end success"]
    rule = ("Feature denominator includes all assigned feature slots, including suites that never started. "
            "Both features and valid delivery are separate run-level metrics; end-to-end requires both.")
    compare("01-initial-single-multi", "Initial Single vs. Multi comparison", "Five tasks, three runs per task and arm",
            sum((rates(initial, arm) for arm in ("Single", "Multi")), []), ("Single", "Multi"), metrics,
            [src(old_summary)], rule + " Uses archived delivery_valid.",
            "Source: initial campaign summary.json. Feature slots: 30 per arm; runs: 15 per arm.\n"
            "End-to-end success requires both official features and a valid delivery.")
    arms = ("Baseline", "Strict", "Selective")
    compare("02-native-budget-results", "Results under the 1.2M-token team budget", "Five tasks, one run per task and arm",
            sum((rates(current, arm) for arm in arms), []), arms, metrics, [src(new_summary)], rule,
            "Source: Selective Guard V2 summary.json. Feature slots: 10 per arm; runs: 5 per arm.\n"
            "End-to-end success requires both official features and a valid delivery.")
    return current, arms, new_summary


def scatter(current, arms, source):
    rows = [{"level": "Run", **r, "feature_slots": 2, "feature_pass_percent": r["feature_pass"]*50}
            for r in current]
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 5.6))
    fig.subplots_adjust(left=.095, right=.955, bottom=.22, top=.755, wspace=.33)
    headings(fig, "Official feature passes vs. token use", "Run-level observations and cumulative results by arm")
    for arm, marker in zip(arms, ("o", "s", "^")):
        subset = [r for r in current if r["method"] == arm]
        a.scatter([r["tokens"]/1e6 for r in subset], [r["feature_pass"]*50 for r in subset], s=77,
                  color=COLORS[arm], marker=marker, label=arm, alpha=.9, edgecolor="white", zorder=3)
        tokens = sum(r["tokens"] for r in subset)
        count = sum(r["feature_pass"] for r in subset)
        rows.append({"level": "Arm total", "method": arm, "tokens": tokens, "feature_pass": count, "feature_slots": 10,
                     "feature_pass_percent": count*10})
        b.scatter(tokens/1e6, count*10, s=108, c=COLORS[arm], marker=marker, zorder=3)
        b.annotate(arm, (tokens/1e6, count*10), xytext=(0, 12), textcoords="offset points", ha="center")
    for ax, label, title in ((a, "Tokens per run (millions)", "Individual runs"), (b, "Tokens across five runs (millions)", "Arm totals")):
        ax.set(xlabel=label, ylabel="Official feature pass rate", ylim=(-8, 113), yticks=(0, 25, 50, 75, 100))
        ax.yaxis.set_major_formatter(PercentFormatter(100))
        ax.set_title(title, fontsize=15)
        ax.grid(alpha=.21)
    a.legend(frameon=False, loc="upper left", fontsize=10)
    b.set_xlim(3.15, 4.95)
    export("03-passes-vs-tokens", "Official feature passes vs. token use", fig, rows, [src(source)],
           "Run-level rates divide by two assigned features; arm rates divide by ten. Token counts are raw totals.",
           "Source: Selective Guard V2 summary.json. One run per task and arm; all 15 runs included.")


def timelines():
    path, events = trace("hash-regex/strict")
    guard = NEW / "hash-regex/strict/generation/handoff-admission"
    evidence = guard / "events.json"
    states = [v for v in read(evidence) if v["route"] == "final_submit"]
    paths = [guard / r["verification_key"] / "candidate.patch" for r in states]
    deltas = ["\n".join(difflib.unified_diff(a.read_text(encoding="utf8").splitlines(),
                                         b.read_text(encoding="utf8").splitlines(), fromfile=a.parent.name,
                                         tofile=b.parent.name, n=3)) + "\n" for a,b in zip(paths, paths[1:])]
    assert len(states) == 3 and '-+        """' in deltas[0] and '++        r"""' in deltas[0]
    labels = ("Public check rejects submission", "Syntax fixed; focused test file missing", "Final submission accepted")
    displays = ("SyntaxError: invalid escape sequence '\\d'. Source change before the next submit: "
                '        """  to  r"""  in the IsRegex constructor docstring.',
                "focused_tests_unavailable ['tests/test_regex.py']. The Integrator adds the registered test file.",
                "Submitted. Your turn ends here. Verified frozen patch matches the evaluated artifact; "
                "official Hash 71/71 and Regex 57/57.")
    rows = []
    for i, step in enumerate((261, 281, 293)):
        actual = events[step]["payload"]["result"]
        rows.append({"step": step, "step_label": f"Step {step}", "label": labels[i], "display": displays[i],
                     "color": ("Red","Gray","Blue")[i], "verdict": states[i]["status"], "recorded_feedback": actual,
                     "candidate_sha256": states[i]["identity"]["candidate_sha256"],
                     "diff_to_next_submit": deltas[i] if i < 2 else None})
    cards("04-strict-repair-timeline", "Strict Hash–Regex: repair after public feedback",
          "Three Integrator submissions, linked by the frozen source differences", rows,
          [src(path), src(evidence), *map(src, paths), *[src(NEW / f"hash-regex/strict/evaluation-feature{n}.json")
                                                       for n in (7,8)]],
          "Submit steps are from the trajectory; diff compares exact frozen patch texts. The added test appears "
          "between 281 and 293. Full feedback and both diffs are included in the CSV and JSON.",
          "Source: Strict Hash–Regex trajectory and Handoff Guard frozen patches.\n"
          "Diff shown: IsRegex.__init__ docstring; full recorded feedback and patch differences are in the data.",
          {"source_diff_excerpt": '--- a/dirty_equals/_other.py\n+++ b/dirty_equals/_other.py\n'
           '@@ -158 +158 @@\n-        """\n+        r"""\n',
           "source_edit_step": events[273], "focused_test_addition_step": events[289]})

    path, events = trace("ip-url/selective")
    gen = NEW / "ip-url/selective/generation"
    result_path = NEW / "ip-url/selective/result.json"
    result = read(result_path)
    assert (gen/"coder_a-candidate.patch").read_bytes() == (gen/"evaluation-candidate.patch").read_bytes()
    phases = [
        ("211–215", "Verified URL candidate reaches the Integrator",
         "Coder B submits IsURL. The host inventory lists URL as verified and IP as unverified.", [211,212,215], "Blue"),
        ("228–240", "URL patch fails after IP enters the worktree",
         "Direct and three-way attempts report conflicts or an index mismatch in dirty_equals/__init__.py and _other.py.",
         [228,236,240], "Red"),
        ("272–276", "A fresh apply sequence reaches the same conflict",
         "IP applies successfully (a_apply=0); URL fails (b_apply=1). Three-way application still fails.", [272,276], "Red"),
        ("304–312", "Three repeated command batches are blocked",
         "The Runtime blocks repeated git apply --check commands at steps 304, 308, and 312.", [304,308,312], "Gray"),
        ("313", "The Runtime stops the Integrator",
         "loop block limit reached: 3 unproductive tool batches.", [313], "Red"),
        ("Evaluation", "URL is absent from the scored patch",
         "The scored patch is byte-identical to Coder A's IP patch. Official URL collection fails on the missing IsURL import.",
         [], "Red"),
    ]
    rows = [{"step_label": k, "label": name, "display": d, "steps": ids, "color": color,
             "events": [events[i] for i in ids]} for k,name,d,ids,color in phases]
    cards("07-selective-ip-url-chain", "Selective IP–URL: verified candidate lost at integration",
          "The URL patch reached the Integrator; the scored patch retained IP only", rows,
          [src(path), src(result_path), src(gen/"coder_a-candidate.patch"), src(gen/"evaluation-candidate.patch"),
           src(NEW/"ip-url/selective/evaluation-feature4.json")],
          "Steps are original trajectory IDs. Artifact identity is a byte comparison. The official URL log "
          "records ImportError during collection.",
          "Source: Selective IP–URL trajectory, candidate inventory, scored patch, and official feature 4 log.",
          {"candidate_inventory": result["candidate_inventory"],
           "feature4_evaluation": read(NEW/"ip-url/selective/evaluation-feature4.json")})


def counts():
    entries = []
    paths = []
    for arm in ("Strict", "Selective"):
        for d in [NEW/task/arm.lower()/"generation/dispatch-events.json"
                  for task in ("ip-url","phone-card","hash-regex","ip-color","url-card")]:
            paths.append(d)
            for event in read(d):
                if event["route"] == "proposal":
                    entries.append({"method": arm,"task": d.parents[2].name, "status": event["status"],
                                    "normalized": bool(event.get("normalizations")), "source": src(d)})
    rows = []
    for arm in ("Strict","Selective"):
        v = [e for e in entries if e["method"] == arm]
        rows.extend({"method": arm, "metric": k, "count": n} for k,n in (
            ("Proposals",len(v)),("Rejected",sum(e["status"]=="fail" for e in v)),
            ("Normalized",sum(e["normalized"] for e in v))))
    fig, ax = plt.subplots(figsize=(9.5,5.1))
    fig.subplots_adjust(left=.12,right=.965,bottom=.23,top=.74)
    headings(fig,"Dispatch proposals and validator outcomes","Counts across five runs per Guard arm")
    for i, arm in enumerate(("Strict","Selective")):
        data = [r["count"] for r in rows if r["method"] == arm]
        bars = ax.bar(np.arange(3)+(i-.5)*.28,data,.24,label=arm,color=COLORS[arm],zorder=3)
        ax.bar_label(bars,padding=4)
    ax.set(xticks=[0,1,2],xticklabels=["Proposals","Rejected","Normalized"],ylim=(0,23),ylabel="Event count")
    ax.legend(frameon=False,ncols=2,loc="upper right")
    ax.grid(axis="y",alpha=.22)
    export("05-dispatch-outcomes","Dispatch proposals and validator outcomes",fig,rows,list(map(src,paths)),
           "Counts proposal events; rejected means status fail; normalized means a nonempty normalizations field.",
           "Source: 10 Strict and Selective dispatch-events.json files. Publication receipts are excluded.",{"proposals":entries})

    local = {(f"{task}/{arm}", 6) for task in ("phone-card", "url-card") for arm in ("baseline", "strict", "selective")}
    local |= {("ip-url/selective",1), ("hash-regex/selective",7), ("ip-color/baseline",9),
              ("ip-color/selective",1), ("ip-color/selective",9)}
    integration = {("hash-regex/baseline",7), ("ip-url/selective",4)}
    cases = [{"run": row["arm"], "feature": f["feature"], "source": src(NEW / row["arm"] /
              f"evaluation-feature{f['feature']}.json")}
             for row in read(NEW/"summary.json")["arms"] for f in row["evaluations"] if f["passed"] is not True]
    labels = ["Local defect evidence", "Confirmed integration loss", "Unresolved attribution"]
    for case in cases:
        key = (case["run"],case["feature"])
        case["category"] = labels[0] if key in local else labels[1] if key in integration else labels[2]
    stage = [{"category": name, "count": sum(c["category"]==name for c in cases),
              "denominator": len(cases), "cases": [c for c in cases if c["category"]==name]} for name in labels]
    assert [r["count"] for r in stage] == [11,2,4]
    fig, ax = plt.subplots(figsize=(9.6,4.7))
    fig.subplots_adjust(left=.33,right=.93,bottom=.25,top=.73)
    headings(fig,"Stage attribution of 17 official feature failures","All three methods in the 15-run campaign")
    bars = ax.barh(range(3),[r["count"] for r in stage],color=[COLORS["Blue"],COLORS["Red"],COLORS["Gray"]],height=.48)
    ax.bar_label(bars,labels=[f'{r["count"]}/17' for r in stage],padding=6)
    ax.set(yticks=range(3),yticklabels=[r["category"] for r in stage],xlim=(0,14),xlabel="Failed feature slots")
    ax.invert_yaxis()
    ax.grid(axis="x",alpha=.20)
    export("06-failure-attribution","Stage attribution of 17 official feature failures",fig,stage,
           [src(NEW/"summary.json"),src(NEW/"campaign.json"),src(NEW/"*/generation/*-candidate.patch")],
           "Read-only candidate and final-source audit: 6 local generic-interface defects and 5 local behavior "
           "defects with retained implementations; two present in Coder patches but absent in the final patch; "
           "four changed implementations with unresolved attribution. This was not an isolated official Coder re-score.",
           "Source: Selective Guard V2 official logs and archived Coder/final patch audit.\n"
           "Local evidence includes source comparisons; attribution is unresolved for four feature slots.")


def replay():
    rows = []
    base = LAB/"workspaces/docker-deepseek-v1/ip-url-single-r1"
    campaign = read(NEW/"campaign.json")
    if not base.exists():
        archived = read(OUT / "08-patch-replay.json")
        rows = archived["rows"]
    else:
        with TemporaryDirectory() as tmp:
            def git(*args):
                return subprocess.run(["git","-C",tmp,*map(str,args)],capture_output=True)
            clone = git("clone","--quiet","--shared",base,".")
            if clone.returncode:
                raise RuntimeError(clone.stderr.decode())
            for run in campaign["runs"]:
                cell = run["arm"]
                g = NEW/cell/"generation"
                A,B = [g/f"coder_{r}-candidate.patch" for r in "ab"]
                final = g/"evaluation-candidate.patch"
                if not final.exists():
                    final = g/"raw-candidate.patch"
                for role,p in zip(("Coder A","Coder B","Scored final"),(A,B,final)):
                    git("read-tree",campaign["base_commit"]).check_returncode()
                    res = git("apply","--cached",p)
                    rows.append({"run":cell,"check":"Independent apply","role_or_order":role,"outcome":"Applied"
                                 if res.returncode==0 else "Failed","paths":[src(p)],"exit_code":res.returncode})
                for order,first,second in (("A to B",A,B),("B to A",B,A)):
                    git("read-tree",campaign["base_commit"]).check_returncode()
                    git("apply","--cached",first).check_returncode()
                    res = git("apply","--cached","--3way",second)
                    conflicts = sorted({s.split("\t")[-1] for s in git("ls-files","-u").stdout.decode().splitlines()})
                    rows.append({"run":cell,"check":"Three-way merge","role_or_order":order,"outcome":"Conflict"
                                 if conflicts else "Failed" if res.returncode else "Applied","paths":[src(first),src(second)],
                                 "exit_code":res.returncode,"conflict_paths":conflicts})
    audit = Counter((r["check"],r["outcome"]) for r in rows)
    assert audit == {("Independent apply","Applied"):45,("Three-way merge","Conflict"):30}
    fig, ax = plt.subplots(figsize=(9.6,4.35))
    fig.subplots_adjust(left=.29,right=.94,top=.70,bottom=.26)
    headings(fig,"Archived patch application and merge checks","Fixed Git base, isolated index, two merge orders per run")
    bars = ax.barh([0,1],[45,30],height=.43,color=[COLORS["Blue"],COLORS["Red"]])
    ax.bar_label(bars,labels=["45/45 applied","30/30 conflicted"],padding=6)
    ax.set(yticks=[0,1],yticklabels=["Independent apply","Three-way merge"],xlim=(0,59),xlabel="Checks")
    ax.invert_yaxis()
    ax.grid(axis="x",alpha=.20)
    export("08-patch-replay","Archived patch application and merge checks",fig,rows,[src(NEW/"campaign.json")],
           "45 independent applies = 30 Coder plus 15 scored patches; 30 merges = 15 pairs × both orders. "
           "Check uses git apply --cached and git apply --cached --3way. No source is executed.",
           "Source: 15-run campaign manifest and archived patches; each CSV row records its input paths.\n"
           "Merge conflicts were identified from unmerged Git index entries before any manual resolution.",
           {"aggregate":[{"check":k,"outcome":v,"count":n} for (k,v),n in audit.items()]})


def main_runs():
    rows = []
    for round_number, directory in enumerate(MAIN_GROUPS, 1):
        summary = read(directory / "summary.json")
        for item in summary["arms"]:
            method = item["arm"].split("/")[-1]
            if method not in {"baseline", "strict"}:
                continue
            task = item["arm"].split("/")[0]
            result_path = directory / task / method / "result.json"
            result = read(result_path)
            rows.append({
                "round": round_number,
                "experiment_group": directory.name,
                "task": task,
                "method": "Baseline" if method == "baseline" else "Strict",
                "run_id": result["run_id"],
                "feature_pass": item["feature_pass"],
                "feature_pass_percent": item["feature_pass"] * 50,
                "both": bool(item["double_feature_pass"]),
                "accepted": bool(item["accepted"]),
                "end_to_end": bool(item["double_feature_pass"] and item["accepted"]),
                "tokens": item["tokens"],
                "requests": item["requests"],
                "elapsed_seconds": item["elapsed_seconds"],
                "result_source": src(result_path),
                "summary_source": src(directory / "summary.json"),
                "trace_source": src(directory / task / method / "generation/artifacts/trajectory.jsonl"),
            })
    assert len(rows) == 30
    return rows


def main_results_figure(rows):
    metrics = (
        ("Full-task pass", "both", 15),
        ("Feature pass", "feature_pass", 30),
        ("Accepted delivery", "accepted", 15),
        ("End-to-end success", "end_to_end", 15),
    )
    chart_rows = []
    for method in ("Baseline", "Strict"):
        subset = [row for row in rows if row["method"] == method]
        for label, field, denominator in metrics:
            numerator = sum(row[field] for row in subset)
            chart_rows.append({"method": method, "metric": label, "numerator": numerator,
                               "denominator": denominator, "percent": 100 * numerator / denominator})
        chart_rows.append({"method": method, "metric": "Total tokens", "value": sum(row["tokens"] for row in subset)})
        chart_rows.append({"method": method, "metric": "Model requests", "value": sum(row["requests"] for row in subset)})

    fig = plt.figure(figsize=(11.4, 7.7))
    gs = fig.add_gridspec(2, 2, left=.09, right=.965, bottom=.14, top=.77, hspace=.55, wspace=.33,
                          height_ratios=(2.15, 1))
    headings(fig, "Main results across three repetitions", "Five tasks × three repetitions × two methods = 30 runs")
    ax = fig.add_subplot(gs[0, :])
    x = np.arange(4)
    width = .34
    for i, method in enumerate(("Baseline", "Strict")):
        values = [next(row for row in chart_rows if row["method"] == method and row["metric"] == label)
                  for label, _, _ in metrics]
        bars = ax.bar(x + (i-.5)*width, [row["percent"] for row in values], width*.86,
                      color=COLORS[method], label="CollabGuard (Strict)" if method == "Strict" else method, zorder=3)
        ax.bar_label(bars, labels=[f'{row["percent"]:.1f}%' for row in values], padding=4, fontsize=10.5)
    ax.set(xticks=x, xticklabels=[label.replace(" ", "\n", 1) for label, _, _ in metrics],
           ylabel="Rate", ylim=(0, 76))
    ax.yaxis.set_major_formatter(PercentFormatter(100))
    ax.grid(axis="y", alpha=.22)
    ax.legend(frameon=False, ncols=2, loc="upper left")

    for panel, metric, ylabel, scale in ((fig.add_subplot(gs[1, 0]), "Total tokens", "Tokens (millions)", 1e6),
                                          (fig.add_subplot(gs[1, 1]), "Model requests", "Requests", 1)):
        values = [next(row["value"] for row in chart_rows if row["method"] == method and row["metric"] == metric)
                  for method in ("Baseline", "Strict")]
        bars = panel.bar([0, 1], [value/scale for value in values], width=.54,
                         color=[COLORS["Baseline"], COLORS["Strict"]], zorder=3)
        labels = [f"{value/1e6:.2f}M" if scale == 1e6 else f"{value:,}" for value in values]
        panel.bar_label(bars, labels=labels, padding=4)
        panel.set(xticks=[0, 1], xticklabels=["Baseline", "CollabGuard\n(Strict)"], ylabel=ylabel)
        panel.grid(axis="y", alpha=.2)
        panel.set_ylim(0, max(value/scale for value in values)*1.25)
    export("09-main-results-three-repetitions", "Main results across three repetitions", fig, chart_rows,
           [src(path / "summary.json") for path in MAIN_GROUPS],
           "Rates include all 30 runs and all 60 assigned feature slots. Accepted delivery uses the same campaign "
           "summary field for both methods; end-to-end requires both official features and accepted delivery.",
           "Source: three frozen campaign summaries. Failed, stopped, and API-error runs remain in every denominator.",
           {"run_rows": rows})


def main_scatter_figure(rows):
    fig, ax = plt.subplots(figsize=(10.4, 6.25))
    fig.subplots_adjust(left=.11, right=.96, bottom=.19, top=.78)
    headings(fig, "Feature pass rate vs. token use", "All 30 main-experiment runs; large X marks each method mean")
    markers = {"Baseline": "o", "Strict": "s"}
    for method in ("Baseline", "Strict"):
        subset = [row for row in rows if row["method"] == method]
        label = "CollabGuard (Strict)" if method == "Strict" else method
        ax.scatter([row["tokens"] for row in subset], [row["feature_pass_percent"] for row in subset],
                   s=64, color=COLORS[method], marker=markers[method], alpha=.73, edgecolor="white", label=label, zorder=3)
        mean_tokens = sum(row["tokens"] for row in subset) / len(subset)
        mean_pass = sum(row["feature_pass"] for row in subset) / (2*len(subset)) * 100
        ax.scatter(mean_tokens, mean_pass, s=210, color=COLORS[method], marker="X", edgecolor="white", zorder=5)
        ax.annotate(f"{label} mean\n{mean_tokens/1e3:.0f}k tokens, {mean_pass:.1f}%",
                    (mean_tokens, mean_pass), xytext=(10, 10 if method == "Strict" else -38),
                    textcoords="offset points", fontsize=10, color=COLORS[method])
    ax.set(xlabel="Tokens per run", ylabel="Official feature pass rate", yticks=(0, 50, 100), ylim=(-9, 112))
    ax.yaxis.set_major_formatter(PercentFormatter(100))
    ax.ticklabel_format(style="plain", axis="x")
    ax.grid(alpha=.22)
    ax.legend(frameon=False, loc="lower right")
    export("10-main-passes-vs-tokens", "Feature pass rate vs. token use", fig, rows,
           [src(path / "summary.json") for path in MAIN_GROUPS],
           "Each point is one online run. The run-level rate is passed official features / 2; method means use 30 "
           "assigned feature slots. Selective and offline replays are excluded.",
           "Source: three frozen campaign summaries. All Baseline and Strict runs are shown, including failures.")


def guard_intervention_figure():
    run_records = []
    sources = []
    for round_number, directory in enumerate(MAIN_GROUPS, 1):
        for task_dir in sorted(directory.iterdir()):
            result_path = task_dir / "strict/result.json"
            if not result_path.exists():
                continue
            dispatch_path = task_dir / "strict/generation/dispatch-events.json"
            result = read(result_path)
            dispatch = read(dispatch_path)
            proposals = [event for event in dispatch if event.get("route") == "proposal"]
            initial = proposals[:2]
            revised = proposals[2:]
            recovery = result.get("validation_and_recovery") or {}
            deliveries = list((recovery.get("verified_coder_deliveries") or {}).values())
            deliveries += list((recovery.get("unverified_coder_recovery") or {}).values())
            cleaned = [item for item in deliveries if item.get("removed_paths")]
            attempts = (result.get("verified_delivery") or {}).get("attempts") or []
            feedback = [item for item in attempts if "rejected" in item]
            accepted = bool((result.get("verified_delivery") or {}).get("accepted_artifact"))
            run_records.append({
                "round": round_number, "task": task_dir.name,
                "run_id": result["run_id"],
                "dispatch_revision": bool(revised),
                "dispatch_initial_statuses": [item.get("status") for item in initial],
                "dispatch_revised_statuses": [item.get("status") for item in revised],
                "dispatch_proposal_events": len(proposals),
                "handoff_cleanup": bool(cleaned),
                "handoff_cleanup_events_in_final_inventory": len(cleaned),
                "removed_paths": sorted({path for item in cleaned for path in item.get("removed_paths", [])}),
                "final_feedback": bool(feedback),
                "final_feedback_events": len(feedback),
                "accepted_after_feedback": bool(feedback and accepted),
                "accepted_delivery": accepted,
                "dispatch_source": src(dispatch_path),
                "result_source": src(result_path),
            })
            sources.extend([src(dispatch_path), src(result_path)])
    assert len(run_records) == 15
    dispatch_runs = sum(row["dispatch_revision"] for row in run_records)
    cleanup_runs = sum(row["handoff_cleanup"] for row in run_records)
    feedback_runs = sum(row["final_feedback"] for row in run_records)
    success_runs = sum(row["accepted_after_feedback"] for row in run_records)
    assert (dispatch_runs, cleanup_runs, feedback_runs, success_runs) == (11, 5, 3, 2)
    rows = [
        {"metric": "Dispatch assignment revised", "run_count": dispatch_runs, "denominator": 15,
         "percent": 100*dispatch_runs/15, "unit": "Strict runs"},
        {"metric": "Protected-test edit cleaned", "run_count": cleanup_runs, "denominator": 15,
         "percent": 100*cleanup_runs/15, "unit": "Strict runs"},
        {"metric": "Final-delivery feedback", "run_count": feedback_runs, "denominator": 15,
         "percent": 100*feedback_runs/15, "unit": "Strict runs"},
        {"metric": "Accepted after feedback", "run_count": success_runs, "denominator": feedback_runs,
         "percent": 100*success_runs/feedback_runs, "unit": "feedback-affected runs"},
    ]
    fig, ax = plt.subplots(figsize=(10.5, 5.45))
    fig.subplots_adjust(left=.34, right=.94, bottom=.23, top=.76)
    headings(fig, "Guard interventions in 15 Strict runs", "Run counts; categories overlap and must not be summed")
    y = np.arange(len(rows))
    bars = ax.barh(y, [row["run_count"] for row in rows], height=.48,
                   color=[COLORS["Strict"], COLORS["Strict"], COLORS["Gray"], COLORS["Blue"]], zorder=3)
    ax.bar_label(bars, labels=[f'{row["run_count"]}/{row["denominator"]} {row["unit"]}' for row in rows],
                 padding=6, fontsize=10.5)
    ax.set(yticks=y, yticklabels=[row["metric"] for row in rows], xlabel="Runs", xlim=(0, 15.8))
    ax.invert_yaxis()
    ax.grid(axis="x", alpha=.2)
    export("11-main-guard-interventions", "Guard interventions in 15 Strict runs", fig, rows,
           sorted(set(sources)),
           "Dispatch revision means a rejected initial formal proposal produced a second proposal pair. Cleanup is "
           "counted once per run from final recovery inventory. Final feedback counts affected runs, not feedback events.",
           "Source: 15 Strict dispatch event logs and result records. Categories overlap; 2/3 is conditional on feedback.",
           {"run_records": run_records,
            "event_totals": {"dispatch_proposals": sum(r["dispatch_proposal_events"] for r in run_records),
                             "rejected_initial_dispatch_proposals": sum(
                                 status == "fail" for r in run_records for status in r["dispatch_initial_statuses"]),
                             "revised_dispatch_proposals": sum(
                                 len(r["dispatch_revised_statuses"]) for r in run_records),
                             "revised_dispatch_pass": sum(
                                 status == "pass" for r in run_records for status in r["dispatch_revised_statuses"]),
                             "revised_dispatch_abstain": sum(
                                 status == "abstain" for r in run_records for status in r["dispatch_revised_statuses"]),
                             "cleanup_inventory_entries": sum(r["handoff_cleanup_events_in_final_inventory"] for r in run_records),
                             "final_feedback_events": sum(r["final_feedback_events"] for r in run_records)}})


def write_figure_readme():
    descriptions = {
        "01": ("Initial Single vs. Multi comparison", "Initial matched campaign: 15 Single and 15 Team runs."),
        "02": ("Results under the 1.2M-token team budget", "Screening experiment: five runs each for Baseline, Strict, and Selective."),
        "03": ("Official feature passes vs. token use", "Screening experiment: all 15 first-round runs."),
        "04": ("Strict Hash–Regex repair timeline", "Historical Step 261/281/293 fixed-trajectory case."),
        "05": ("Dispatch proposals and validator outcomes", "First-round Strict and Selective dispatch event counts."),
        "06": ("Stage attribution of 17 official feature failures", "First-round audit only; not extended to R2/R3."),
        "07": ("Selective IP–URL integration chain", "First-round Selective failure case."),
        "08": ("Archived patch application and merge checks", "First-round fixed-patch audit: 45 applies and 30 merge attempts."),
        "09": ("Main results across three repetitions", "Main comparison: 15 Baseline and 15 Strict runs."),
        "10": ("Main feature passes vs. tokens", "All 30 main-comparison runs; Selective excluded."),
        "11": ("Main Guard interventions", "Fifteen Strict runs; run counts and conditional feedback outcome."),
    }
    stems = sorted({path.stem for path in OUT.glob("[0-9][0-9]-*.json")})
    lines = ["# CooperBench evidence figures", "", f"Font: {FONT}. White backgrounds. PNG files are exported at 300 dpi; SVG text remains editable.", "",
             "Figures 01–08 preserve their original historical scope. Figures 09–11 use the three-round Baseline/Strict main experiment.", "", "## Figures and data", ""]
    for stem in stems:
        number = stem[:2]
        title, scope = descriptions[number]
        links = " · ".join(f"[{ext.upper()}]({stem}.{ext})" for ext in ("svg", "pdf", "png", "csv", "json"))
        data = read(OUT / f"{stem}.json")
        lines += [f"### {number} · {title}", "", links, "", scope, "", data.get("method", ""), "",
                  "Data sources are listed in the companion JSON; row-level source paths are included where applicable.", ""]
    lines += ["## Reproduce", "", "From the repository root:", "", "```bash", "python figures/cooperbench-evidence/plot.py", "```", "",
              "Use `--only-new` to rebuild only Figures 09–11. Figure 08 is redrawn from its archived row-level audit when the original local Git baseline is unavailable; this does not rerun the patch audit.", "",
              "[Authoring source](plot.py)", ""]
    (OUT / "README.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only-new", action="store_true", help="rebuild only Figures 09–11")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not args.only_new:
        scatter(*prepare_data())
        timelines()
        counts()
        replay()
    runs = main_runs()
    main_results_figure(runs)
    main_scatter_figure(runs)
    guard_intervention_figure()
    write_figure_readme()
