# CooperBench evidence figures

Font: Times New Roman. White backgrounds. PNG files are exported at 300 dpi; SVG text remains editable.

Figures 01–08 preserve their original historical scope. Figures 09–11 use the three-round Baseline/Strict main experiment.

## Figures and data

### 01 · Initial Single vs. Multi comparison

[SVG](01-initial-single-multi.svg) · [PDF](01-initial-single-multi.pdf) · [PNG](01-initial-single-multi.png) · [CSV](01-initial-single-multi.csv) · [JSON](01-initial-single-multi.json)

Initial matched campaign: 15 Single and 15 Team runs.

Feature denominator includes all assigned feature slots, including suites that never started. Both features and valid delivery are separate run-level metrics; end-to-end requires both. Uses archived delivery_valid.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 02 · Results under the 1.2M-token team budget

[SVG](02-native-budget-results.svg) · [PDF](02-native-budget-results.pdf) · [PNG](02-native-budget-results.png) · [CSV](02-native-budget-results.csv) · [JSON](02-native-budget-results.json)

Screening experiment: five runs each for Baseline, Strict, and Selective.

Feature denominator includes all assigned feature slots, including suites that never started. Both features and valid delivery are separate run-level metrics; end-to-end requires both.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 03 · Official feature passes vs. token use

[SVG](03-passes-vs-tokens.svg) · [PDF](03-passes-vs-tokens.pdf) · [PNG](03-passes-vs-tokens.png) · [CSV](03-passes-vs-tokens.csv) · [JSON](03-passes-vs-tokens.json)

Screening experiment: all 15 first-round runs.

Run-level rates divide by two assigned features; arm rates divide by ten. Token counts are raw totals.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 04 · Strict Hash–Regex repair timeline

[SVG](04-strict-repair-timeline.svg) · [PDF](04-strict-repair-timeline.pdf) · [PNG](04-strict-repair-timeline.png) · [CSV](04-strict-repair-timeline.csv) · [JSON](04-strict-repair-timeline.json)

Historical Step 261/281/293 fixed-trajectory case.

Submit steps are from the trajectory; diff compares exact frozen patch texts. The added test appears between 281 and 293. Full feedback and both diffs are included in the CSV and JSON.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 05 · Dispatch proposals and validator outcomes

[SVG](05-dispatch-outcomes.svg) · [PDF](05-dispatch-outcomes.pdf) · [PNG](05-dispatch-outcomes.png) · [CSV](05-dispatch-outcomes.csv) · [JSON](05-dispatch-outcomes.json)

First-round Strict and Selective dispatch event counts.

Counts proposal events; rejected means status fail; normalized means a nonempty normalizations field.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 06 · Stage attribution of 17 official feature failures

[SVG](06-failure-attribution.svg) · [PDF](06-failure-attribution.pdf) · [PNG](06-failure-attribution.png) · [CSV](06-failure-attribution.csv) · [JSON](06-failure-attribution.json)

First-round audit only; not extended to R2/R3.

Read-only candidate and final-source audit: 6 local generic-interface defects and 5 local behavior defects with retained implementations; two present in Coder patches but absent in the final patch; four changed implementations with unresolved attribution. This was not an isolated official Coder re-score.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 07 · Selective IP–URL integration chain

[SVG](07-selective-ip-url-chain.svg) · [PDF](07-selective-ip-url-chain.pdf) · [PNG](07-selective-ip-url-chain.png) · [CSV](07-selective-ip-url-chain.csv) · [JSON](07-selective-ip-url-chain.json)

First-round Selective failure case.

Steps are original trajectory IDs. Artifact identity is a byte comparison. The official URL log records ImportError during collection.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 08 · Archived patch application and merge checks

[SVG](08-patch-replay.svg) · [PDF](08-patch-replay.pdf) · [PNG](08-patch-replay.png) · [CSV](08-patch-replay.csv) · [JSON](08-patch-replay.json)

First-round fixed-patch audit: 45 applies and 30 merge attempts.

45 independent applies = 30 Coder plus 15 scored patches; 30 merges = 15 pairs × both orders. Check uses git apply --cached and git apply --cached --3way. No source is executed.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 09 · Main results across three repetitions

[SVG](09-main-results-three-repetitions.svg) · [PDF](09-main-results-three-repetitions.pdf) · [PNG](09-main-results-three-repetitions.png) · [CSV](09-main-results-three-repetitions.csv) · [JSON](09-main-results-three-repetitions.json)

Main comparison: 15 Baseline and 15 Strict runs.

Rates include all 30 runs and all 60 assigned feature slots. Accepted delivery uses the same campaign summary field for both methods; end-to-end requires both official features and accepted delivery.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 10 · Main feature passes vs. tokens

[SVG](10-main-passes-vs-tokens.svg) · [PDF](10-main-passes-vs-tokens.pdf) · [PNG](10-main-passes-vs-tokens.png) · [CSV](10-main-passes-vs-tokens.csv) · [JSON](10-main-passes-vs-tokens.json)

All 30 main-comparison runs; Selective excluded.

Each point is one online run. The run-level rate is passed official features / 2; method means use 30 assigned feature slots. Selective and offline replays are excluded.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

### 11 · Main Guard interventions

[SVG](11-main-guard-interventions.svg) · [PDF](11-main-guard-interventions.pdf) · [PNG](11-main-guard-interventions.png) · [CSV](11-main-guard-interventions.csv) · [JSON](11-main-guard-interventions.json)

Fifteen Strict runs; run counts and conditional feedback outcome.

Dispatch revision means a rejected initial formal proposal produced a second proposal pair. Cleanup is counted once per run from final recovery inventory. Final feedback counts affected runs, not feedback events.

Data sources are listed in the companion JSON; row-level source paths are included where applicable.

## Reproduce

From the repository root:

```bash
python figures/cooperbench-evidence/plot.py
```

Use `--only-new` to rebuild only Figures 09–11. Figure 08 is redrawn from its archived row-level audit when the original local Git baseline is unavailable; this does not rerun the patch audit.

[Authoring source](plot.py)
