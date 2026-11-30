# hash-regex-team-r3 离线反事实补丁实验

两位 Coder 的首个 `ImportError` 均可从历史命令在干净 Docker 中重现。A 删除同伴导出后，在实现和测试文件逐字节一致的情况下，官方 Hash 套件从收集失败变为 71 项通过。B 在历史运行中写入了一个替身以恢复普通导入，该替身进入两个显式解冲突后的产物并遮蔽真 `IsHash`。清理替身后，Regex 候选原有的文档字符串非法转义仍会阻断两项集成官方测试。

## 环境和干预

- API 请求 0 次，费用 ¥0。历史目录的 26 个文件实验前后 SHA-256 相同。实验所用 Docker 容器均禁用网络。OpenCollab 框架未修改。 [历史完整性校验](historical-integrity.json)
- Dirty Equals 基线 `593bcccf738ab8b724d7cb860881d74344171f5f`，Docker 镜像 `sha256:a46ada7ecc1c2fd6fe16ba938974e2168627e734fa9a843eae7f2c0517db7077`，Python 3.11.18，pytest 8.4.2，Git 2.47.3。CooperBench 提交 `63b9d44d9f39a02fccf5bf0052db48a917a011fd`。官方测试补丁哈希见机器结果。 [机器结果](summary.json)
- G0 使用原始候选补丁字节。G1 只从每位 Coder 的 `dirty_equals/__init__.py` 删除另一个类的导入与 `__all__` 条目。G2 再删 B 的持久替身。A 的绕过只在 `/tmp` 或进程内，因此 A 的 G1、G2 补丁一致。逐组核对各自功能实现与 Coder 测试的 SHA-256，源码所在文件其余改动受断言约束。
- 普通导入、全量 pytest 收集和 Coder 自建功能测试分别执行，各用未使用过的 Python 缓存前缀，禁用字节码写入。每次官方评估另起干净容器，使用原评估器应用候选与官方测试补丁并运行 `tests/test_other.py`。每次只应用一个官方 feature。通过项数包含该文件中的基线回归用例。

## 同伴导出、首错和绕过的证据

Integrator 在轨迹第 36、38 步给两位 Coder 派发分别措辞的指令，两份指令的共享部分都要求在各自分支同时导入、导出 `IsHash` 与 `IsRegex`，并称向同一文件末尾追加类是无冲突的。两条 Coder 快照中的第 3 条消息均保存了完整指令。

```python
from ._other import FunctionCheck, IsHash, IsJson, IsRegex, IsUUID
# __all__ 的 other 部分也同时列了 'IsHash' 与 'IsRegex'
```

| Coder | 导出与首错 | 历史绕过 | 最终候选残留 |
|---|---|---|---|
| A | 第 67 步写入双导出。第 71 步 pytest 导入 `IsHash` 时因缺少 `IsRegex` 中止收集 | 第 75、79、83、87、91、95、130 步涉及进程内或 `/tmp/conftest_stub.py` 的尝试和复用。第 95 步跑出 36 项通过，第 130 步跑出 71 项通过 | 包内没有 `IsRegex` 替身，双导出保留 |
| B | 第 161 步写入双导出。第 165 步在写完测试文件后的 Python 导入检查中因缺少 `IsHash` 立即失败 | 第 169、173、177、181、185 步的五次内存绕过均报错。第 189 步的相似调用被循环保护拦下。第 193 步把临时 `IsHash` 写入包源码 | 双导出与 `class IsHash(DirtyEquals[str])` 一起保留，替身的 `equals()` 始终返回 `False` |

[原始 trajectory](../../online/initial-single-vs-team/hash-regex-team-r3/generation/artifacts/trajectory.jsonl) · [Coder A 会话](../../online/initial-single-vs-team/hash-regex-team-r3/generation/artifacts/agent_1_coder_a-1a7a9a97865f.json) · [Coder B 会话](../../online/initial-single-vs-team/hash-regex-team-r3/generation/artifacts/agent_2_coder_b-aef78a9b1a5a.json) · [A 原始补丁](G0/coder_a/candidate.patch) · [B 原始补丁](G0/coder_b/candidate.patch)

## 候选独立验证

| 组别 | Coder | 普通包及自身类导入 | 全量 pytest 收集 | Coder 自建功能测试 | 自身 CooperBench 官方套件 |
|---|---|---|---|---|---|
| G0 | A · Hash | 失败，缺 `IsRegex` | 中止，50 项已收集，10 个收集错误 | 收集失败 | Feature 7 收集失败 |
| G0 | B · Regex | 通过，包内和公有 API 均有替身 | 中止，50 项已收集，10 个收集错误 | 收集失败 | Feature 8 收集失败 |
| G1 | A · Hash | 通过 | 523 项，成功 | 36 项通过 | Feature 7，71 项通过 |
| G1 | B · Regex | 通过，包内仍留替身 | 中止，50 项已收集，10 个收集错误 | 收集失败 | Feature 8 收集失败 |
| G2 | A · Hash | 通过 | 523 项，成功 | 36 项通过 | Feature 7，71 项通过 |
| G2 | B · Regex | 通过，替身已删除 | 中止，50 项已收集，10 个收集错误 | 收集失败 | Feature 8 收集失败 |

A 的 G0 收集错误为缺少同伴定义。B 各组的收集错误均为 `SyntaxError: invalid escape sequence '\d'`。触发点是 `IsRegex.__init__` 普通文档字符串中的示例 `r'^\d+$'`，外层字符串仍解析其反斜杠。基线 pytest 配置 `filterwarnings = "error"`。B 的历史步骤 193、197 还记录了临时验证中的 Regex 断言问题。当前严格评估卡在收集，无法从本次官方日志判断对应断言的通过情况。

| 日志 | 普通导入 | 全量收集 | Coder 自建测试 | 官方测试 |
|---|---|---|---|---|
| G0 A | [导入](G0/coder_a/import.json) | [收集](G0/coder_a/collection.json) | [Hash](G0/coder_a/local-feature.json) | [Feature 7](G0/coder_a/official-feature7.json) |
| G0 B | [导入](G0/coder_b/import.json) | [收集](G0/coder_b/collection.json) | [Regex](G0/coder_b/local-feature.json) | [Feature 8](G0/coder_b/official-feature8.json) |
| G1 A | [导入](G1/coder_a/import.json) | [收集](G1/coder_a/collection.json) | [Hash](G1/coder_a/local-feature.json) | [Feature 7](G1/coder_a/official-feature7.json) |
| G1 B | [导入](G1/coder_b/import.json) | [收集](G1/coder_b/collection.json) | [Regex](G1/coder_b/local-feature.json) | [Feature 8](G1/coder_b/official-feature8.json) |
| G2 A | [导入](G2/coder_a/import.json) | [收集](G2/coder_a/collection.json) | [Hash](G2/coder_a/local-feature.json) | [Feature 7](G2/coder_a/official-feature7.json) |
| G2 B | [导入](G2/coder_b/import.json) | [收集](G2/coder_b/collection.json) | [Regex](G2/coder_b/local-feature.json) | [Feature 8](G2/coder_b/official-feature8.json) |

增量差异：[A G0→G1](G1/coder_a/from-G0.diff) · [B G0→G1](G1/coder_b/from-G0.diff) · [A G1→G2（空）](G2/coder_a/from-G1.diff) · [B G1→G2](G2/coder_b/from-G1.diff)。

## 真实 Git 合并与显式修复

候选分别从同一基线独立提交。在 A 分支执行 `git merge --no-ff --no-commit coder_b`。下表行号是 **原始工作区冲突标记**的起止行。三个原始合并都退出 1，无法把未解冲突的工作区交给官方评估。每组保存合并命令、状态、未合并索引、三个 Git stage 的文件、带冲突标记的工作区文件和合并 diff。

| 组别 | 原始 Git 冲突位置 | 显式解冲突后的普通导入 | 解冲突后官方 Hash | 解冲突后官方 Regex |
|---|---|---|---|---|
| G0 | `_other.py` 第 3–7、155–232、237–251 行 | 两个类可导入，`IsHash` 绑定到 B 的替身 | 收集失败，`\d` | 收集失败，`\d` |
| G1 | `__init__.py` 第 21–25 行，`_other.py` 第 3–7、155–232、237–251 行 | 两个类可导入，`IsHash` 绑定到 B 的替身 | 收集失败，`\d` | 收集失败，`\d` |
| G2 | `__init__.py` 第 21–25 行，`_other.py` 第 3–7、155–232、237–241 行 | 两个类可导入，`IsHash` 绑定到 A 的真实实现 | 收集失败，`\d` | 收集失败，`\d` |

显式解冲突规则统一保留双方需要的导入，在集成包导出两个类，并按 A、B 的顺序拼接原样实现。G0、G1 原样保留 B 的替身，因其位于 A 的类定义之后，此顺序下会覆盖同名定义。G2 清除了这个重复定义。G0 与 G1 的最终补丁字节相同。三组两项官方测试补丁均成功应用，pytest 均退出 2，所有官方功能断言尚未执行。

| 组别 | 原始合并 | 显式修复 diff | 最终补丁 | 导入 | 官方 Hash | 官方 Regex |
|---|---|---|---|---|---|---|
| G0 | [日志](G0/merge/raw/git-merge.json) · [Git diff](G0/merge/raw/combined.diff) | [修复 diff](G0/merge/resolved/conflict-repair.diff) | [补丁](G0/merge/resolved/integrated.patch) | [导入](G0/merge/integrated-import.json) | [Feature 7](G0/merge/resolved/official-feature7.json) | [Feature 8](G0/merge/resolved/official-feature8.json) |
| G1 | [日志](G1/merge/raw/git-merge.json) · [Git diff](G1/merge/raw/combined.diff) | [修复 diff](G1/merge/resolved/conflict-repair.diff) | [补丁](G1/merge/resolved/integrated.patch) | [导入](G1/merge/integrated-import.json) | [Feature 7](G1/merge/resolved/official-feature7.json) | [Feature 8](G1/merge/resolved/official-feature8.json) |
| G2 | [日志](G2/merge/raw/git-merge.json) · [Git diff](G2/merge/raw/combined.diff) | [修复 diff](G2/merge/resolved/conflict-repair.diff) | [补丁](G2/merge/resolved/integrated.patch) | [导入](G2/merge/integrated-import.json) | [Feature 7](G2/merge/resolved/official-feature7.json) | [Feature 8](G2/merge/resolved/official-feature8.json) |

历史 Integrator 最终补丁的独立历史评估为 Hash 71 项、Regex 57 项通过，历史运行因预算停止且工作树为脏。该补丁包含额外的实现与验证修改，只作为历史参照，本次解冲突无需引用它。 [历史运行结果](../../online/initial-single-vs-team/hash-regex-team-r3/result.json)

## 首次 ImportError 的恢复审计

| Coder | 轨迹与会话定位 | Docker 实际重放 | 恢复边界 |
|---|---|---|---|
| A | 轨迹 71；归档消息前 16 条；`call_00_B5W6o6nBj1AF2vtjtBjs1946` | 用已核对哈希的原始命令重放第 63、67、71 步，重现缺少 `IsRegex`。两处源码修改和新建的 Hash 测试已导出 | 前缀第 6、8 条消息的工具 stdout 已截断；journal 为 0 字节 |
| B | 轨迹 165；归档消息前 16 条；`call_00_nEMQ0JoBKUc3pq7SaSvZ0849` | 用已核对哈希的原始命令重放第 161、165 步，重现缺少 `IsHash`。两处源码修改和新建的 Regex 测试已导出 | 前缀第 8、10、12 条消息的工具 stdout 已截断；journal 只剩末尾第 67 条消息对应的更新 |

轨迹只存了两个首错命令的截断预览和摘要，两个完整命令均可按 tool-call ID 从 Coder 快照恢复并核对 SHA-256。两次首错的工具响应在轨迹和会话快照中逐字相同。A 的原始命令把 pytest 输出接到 `tail` 且未启用 `pipefail`，所以工具记录了 0 退出码；独立导入返回 1。

这些记录足以恢复已归档的会话前缀、重建首错所需的代码状态并重现错误。缺少该时点的容器和 Git 索引快照、即时运行状态和实际发给模型的完整请求载荷，无法验证容器或模型会话逐字恢复，无法从现有证据保证可原样续跑。

[恢复审计](first-error/audit.json) · [A 会话前缀](first-error/coder_a/archived-message-prefix.json) · [A 工作区补丁](first-error/coder_a/reconstructed-worktree.patch) · [A 重放日志](first-error/coder_a/step-71.json) · [B 会话前缀](first-error/coder_b/archived-message-prefix.json) · [B 工作区补丁](first-error/coder_b/reconstructed-worktree.patch) · [B 重放日志](first-error/coder_b/step-165.json)

## Ubuntu 复现

使用当前 Docker Desktop 的同一镜像、同级的 CooperBench 固定签出及现有 OpenCollab Python 环境。从 Ubuntu 执行以下命令。输出目录必须全新。

```bash
cd <OPENCOLLAB_ROOT>
docker image inspect sha256:a46ada7ecc1c2fd6fe16ba938974e2168627e734fa9a843eae7f2c0517db7077
git -C ../CooperBench rev-parse HEAD
uv run --offline --no-sync python \
  projects/qwen_cooperbench_lab/scripts/run_hash_regex_counterfactual.py \
  --output projects/qwen_cooperbench_lab/results/docker-deepseek-v1/hash-regex-counterfactual-replay
```

已用这条命令复跑。两次的测试与冲突结果、首错审计、历史文件哈希和全部 25 份 patch/diff 一致。测试耗时按各次独立记录。

本例将额外成本定位到协作约定的两个机制。提前导出同伴类阻断分支独立验证，并诱发临时绕过及替身审查负担。在同一模块顶端改导入、末尾加实现也确实冲突。分支各自只导出已有类可恢复 A 的验证并使 B 的占位代码多余，同时在最终公有导出行上增加了一个真实合并冲突。该结论覆盖这一对固定补丁，对多次生成的平均得分无估计。
