# CooperBench evidence figures

Font: Times New Roman. White backgrounds. PNG at 300 dpi.
SVG text is editable; PDF embeds the selected font.

## Figures and data

### 01 · Initial Single vs. Multi comparison

[SVG](01-initial-single-multi.svg) · [PDF](01-initial-single-multi.pdf) · [PNG](01-initial-single-multi.png) · [CSV](01-initial-single-multi.csv) · [JSON](01-initial-single-multi.json)

Feature denominator includes all assigned feature slots, including suites that never started. Both features and valid delivery are separate run-level metrics; end-to-end requires both. Uses archived delivery_valid.

Provenance: see the JSON sources field and any per-row source paths.

### 02 · Results under the 1.2M-token team budget

[SVG](02-native-budget-results.svg) · [PDF](02-native-budget-results.pdf) · [PNG](02-native-budget-results.png) · [CSV](02-native-budget-results.csv) · [JSON](02-native-budget-results.json)

Feature denominator includes all assigned feature slots, including suites that never started. Both features and valid delivery are separate run-level metrics; end-to-end requires both.

Provenance: see the JSON sources field and any per-row source paths.

### 03 · Official feature passes vs. token use

[SVG](03-passes-vs-tokens.svg) · [PDF](03-passes-vs-tokens.pdf) · [PNG](03-passes-vs-tokens.png) · [CSV](03-passes-vs-tokens.csv) · [JSON](03-passes-vs-tokens.json)

Run-level rates divide by two assigned features; arm rates divide by ten. Token counts are raw totals.

Provenance: see the JSON sources field and any per-row source paths.

### 04 · Strict Hash–Regex: repair after public feedback

[SVG](04-strict-repair-timeline.svg) · [PDF](04-strict-repair-timeline.pdf) · [PNG](04-strict-repair-timeline.png) · [CSV](04-strict-repair-timeline.csv) · [JSON](04-strict-repair-timeline.json)

Submit steps are from the trajectory; diff compares exact frozen patch texts. The added test appears between 281 and 293. Full feedback and both diffs are included in the CSV and JSON.

Provenance: see the JSON sources field and any per-row source paths.

### 05 · Dispatch proposals and validator outcomes

[SVG](05-dispatch-outcomes.svg) · [PDF](05-dispatch-outcomes.pdf) · [PNG](05-dispatch-outcomes.png) · [CSV](05-dispatch-outcomes.csv) · [JSON](05-dispatch-outcomes.json)

Counts proposal events; rejected means status fail; normalized means a nonempty normalizations field.

Provenance: see the JSON sources field and any per-row source paths.

### 06 · Stage attribution of 17 official feature failures

[SVG](06-failure-attribution.svg) · [PDF](06-failure-attribution.pdf) · [PNG](06-failure-attribution.png) · [CSV](06-failure-attribution.csv) · [JSON](06-failure-attribution.json)

Read-only candidate and final-source audit: 6 local generic-interface defects and 5 local behavior defects with retained implementations; two present in Coder patches but absent in the final patch; four changed implementations with unresolved attribution. This was not an isolated official Coder re-score.

Provenance: see the JSON sources field and any per-row source paths.

### 07 · Selective IP–URL: verified candidate lost at integration

[SVG](07-selective-ip-url-chain.svg) · [PDF](07-selective-ip-url-chain.pdf) · [PNG](07-selective-ip-url-chain.png) · [CSV](07-selective-ip-url-chain.csv) · [JSON](07-selective-ip-url-chain.json)

Steps are original trajectory IDs. Artifact identity is a byte comparison. The official URL log records ImportError during collection.

Provenance: see the JSON sources field and any per-row source paths.

### 08 · Archived patch application and merge checks

[SVG](08-patch-replay.svg) · [PDF](08-patch-replay.pdf) · [PNG](08-patch-replay.png) · [CSV](08-patch-replay.csv) · [JSON](08-patch-replay.json)

45 independent applies = 30 Coder plus 15 scored patches; 30 merges = 15 pairs × both orders. Check uses git apply --cached and git apply --cached --3way. No source is executed.

Provenance: see the JSON sources field and any per-row source paths.

## Reproduce

Run with Python and Matplotlib from any directory.

[Authoring source](plot.py)
