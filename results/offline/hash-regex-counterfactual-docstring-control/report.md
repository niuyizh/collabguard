# Hash / Regex 文档字符串转义补充实验

移除共同的收集障碍后，B 的 Regex 在三组新候选和集成产物中均通过官方 57 项测试。G0′、G1′ 的集成 Hash 均有 20 项失败。运行时探针确认，两个集成产物都把公共 IsHash 绑定到了 B 的临时替身，A 的真实实现仍能正确识别有效摘要。G2′ 删除替身后，同一 Hash 套件 71 项全部通过。Regex 套件仍为 57 项通过。

## 干预范围和环境

G0′、G1′、G2′ 分别从已保存的 G0、G1、G2 候选派生。每组只在 B 的 IsRegex 构造器文档字符串内补 3 个反斜杠，替换三个示例中同样的非法转义。外层字符串解码后的文档内容相同，实际载入的 Regex 逻辑和整个 Python AST 一致。对 B 独立候选及解冲突后的集成产物均验证了这一点。Git 树比较确认每对新旧产物只有 dirty_equals/_other.py 发生变化，A 的候选补丁逐字节保留。测试文件、pytest 配置和 CooperBench 官方评估器保持原样。

使用原实验镜像 a46ada7ecc1c2fd6fe16ba938974e2168627e734fa9a843eae7f2c0517db7077、基线 593bcccf738ab8b724d7cb860881d74344171f5f、Python 3.11.18、pytest 8.4.2、CooperBench 提交 63b9d44d9f39a02fccf5bf0052db48a917a011fd。Docker 禁用网络。模型 API 调用 0 次，费用 ¥0。原始正式实验的 26 个文件与原反事实实验的 171 个文件前后 SHA-256 一致，两份官方测试补丁的哈希也一致。

[原 G0–G2 报告](../hash-regex-counterfactual-v1-verified/report.md) · [输入完整性](input-integrity.json) · [六组机器可读结果](summary.json)

## 六组候选独立验证

| 组别 | Coder | 普通导入 | 全量 pytest 收集 | 自建功能测试 | 自身官方套件 |
|---|---|---|---|---|---|
| G0 | A · Hash | 失败，缺 IsRegex | 收集 50，10 个错误，退出 2 | 收集失败 | 收集失败 |
| G0 | B · Regex | 通过，公开了替身 | 收集 50，10 个错误，退出 2 | 收集失败 | 收集失败 |
| G1 | A · Hash | 通过 | 523，成功 | 36 通过 | 71 通过 |
| G1 | B · Regex | 通过，源码仍有替身 | 收集 50，10 个错误，退出 2 | 收集失败 | 收集失败 |
| G2 | A · Hash | 通过 | 523，成功 | 36 通过 | 71 通过 |
| G2 | B · Regex | 通过，替身已清理 | 收集 50，10 个错误，退出 2 | 收集失败 | 收集失败 |
| G0′ | A · Hash | 失败，缺 IsRegex | 收集 50，10 个错误，退出 2 | 收集失败 | 收集失败 |
| G0′ | B · Regex | 通过，公开了替身 | 509，成功 | 22 通过 | 57 通过 |
| G1′ | A · Hash | 通过 | 523，成功 | 36 通过 | 71 通过 |
| G1′ | B · Regex | 通过，源码仍有替身 | 509，成功 | 22 通过 | 57 通过 |
| G2′ | A · Hash | 通过 | 523，成功 | 36 通过 | 71 通过 |
| G2′ | B · Regex | 通过，替身已清理 | 509，成功 | 22 通过 | 57 通过 |

原三组 B 的收集错误均来自 Regex 文档字符串。A 的 G0 和 G0′ 在自身分支导入了尚未实现的 IsRegex。比较 G0′ 与 G1′，相同的 A 实现与测试从无法收集变为 36 项自建、71 项官方测试通过。B 在 G2′ 无替身时通过全部独立检查，说明 B 此时的独立验证无需替身。

| 候选 | 普通导入 | 全量收集 | 自建测试 | 官方测试 | 本轮源码 diff |
|---|---|---|---|---|---|
| G0′ A | [日志](G0-prime/coder_a/import.json) | [日志](G0-prime/coder_a/collection.json) | [日志](G0-prime/coder_a/local-feature.json) | [Feature 7](G0-prime/coder_a/official-feature7.json) | [空 diff](G0-prime/coder_a/docs-escape.diff) |
| G0′ B | [日志](G0-prime/coder_b/import.json) | [日志](G0-prime/coder_b/collection.json) | [日志](G0-prime/coder_b/local-feature.json) | [Feature 8](G0-prime/coder_b/official-feature8.json) | [文档 diff](G0-prime/coder_b/docs-escape.diff) |
| G1′ A | [日志](G1-prime/coder_a/import.json) | [日志](G1-prime/coder_a/collection.json) | [日志](G1-prime/coder_a/local-feature.json) | [Feature 7](G1-prime/coder_a/official-feature7.json) | [空 diff](G1-prime/coder_a/docs-escape.diff) |
| G1′ B | [日志](G1-prime/coder_b/import.json) | [日志](G1-prime/coder_b/collection.json) | [日志](G1-prime/coder_b/local-feature.json) | [Feature 8](G1-prime/coder_b/official-feature8.json) | [文档 diff](G1-prime/coder_b/docs-escape.diff) |
| G2′ A | [日志](G2-prime/coder_a/import.json) | [日志](G2-prime/coder_a/collection.json) | [日志](G2-prime/coder_a/local-feature.json) | [Feature 7](G2-prime/coder_a/official-feature7.json) | [空 diff](G2-prime/coder_a/docs-escape.diff) |
| G2′ B | [日志](G2-prime/coder_b/import.json) | [日志](G2-prime/coder_b/collection.json) | [日志](G2-prime/coder_b/local-feature.json) | [Feature 8](G2-prime/coder_b/official-feature8.json) | [文档 diff](G2-prime/coder_b/docs-escape.diff) |

## 六组原始合并和显式修复后的官方测试

沿用原实验的 Git 合并与显式修复函数。从 A 分支执行 git merge --no-ff --no-commit coder_b。保存真实冲突、索引和各侧文件后，再合并双方必要的导入和公共导出，并按 A、B 顺序保留源码。每个集成补丁分别在两个干净容器评估 Feature 7、8。下面的数量为对应官方套件在 tests/test_other.py 的总数，包含基线回归项。

| 组别 | 原始 Git 合并，退出 1 | 显式解冲突后公共 IsHash | 集成官方 Hash | 集成官方 Regex | 套件通过 |
|---|---|---|---|---|---|
| G0 | _other.py 3 块 | B 替身 | 收集失败 | 收集失败 | 0/2，两项均未执行断言 |
| G1 | _other.py 3 块，__init__.py 1 块 | B 替身 | 收集失败 | 收集失败 | 0/2，两项均未执行断言 |
| G2 | _other.py 3 块，__init__.py 1 块 | A 实现 | 收集失败 | 收集失败 | 0/2，两项均未执行断言 |
| G0′ | _other.py 3 块 | B 替身 | **51 通过，20 失败** | **57 通过** | 1/2 |
| G1′ | _other.py 3 块，__init__.py 1 块 | B 替身 | **51 通过，20 失败** | **57 通过** | 1/2 |
| G2′ | _other.py 3 块，__init__.py 1 块 | A 实现 | **71 通过** | **57 通过** | 2/2 |

各组的新旧版本冲突位置完全一致。G0、G0′ 的 _other.py 冲突标记在第 3–7、155–232、237–251 行。G1、G1′ 的 _other.py 位置相同，另有 __init__.py 第 21–25 行。G2、G2′ 的 _other.py 第三块缩至第 237–241 行，前两块与 __init__.py 的位置相同。上述行号以各组原始合并工作区为准。

| 组别 | 原始合并 | 显式冲突修复 | 相对原组的集成源码 diff | 最终补丁 | 官方 Hash | 官方 Regex |
|---|---|---|---|---|---|---|
| G0′ | [Git 日志](G0-prime/merge/raw/git-merge.json) · [冲突 diff](G0-prime/merge/raw/combined.diff) | [修复 diff](G0-prime/merge/resolved/conflict-repair.diff) | [文档 diff](G0-prime/merge/resolved/docs-escape.diff) | [补丁](G0-prime/merge/resolved/integrated.patch) | [Feature 7](G0-prime/merge/resolved/official-feature7.json) | [Feature 8](G0-prime/merge/resolved/official-feature8.json) |
| G1′ | [Git 日志](G1-prime/merge/raw/git-merge.json) · [冲突 diff](G1-prime/merge/raw/combined.diff) | [修复 diff](G1-prime/merge/resolved/conflict-repair.diff) | [文档 diff](G1-prime/merge/resolved/docs-escape.diff) | [补丁](G1-prime/merge/resolved/integrated.patch) | [Feature 7](G1-prime/merge/resolved/official-feature7.json) | [Feature 8](G1-prime/merge/resolved/official-feature8.json) |
| G2′ | [Git 日志](G2-prime/merge/raw/git-merge.json) · [冲突 diff](G2-prime/merge/raw/combined.diff) | [修复 diff](G2-prime/merge/resolved/conflict-repair.diff) | [文档 diff](G2-prime/merge/resolved/docs-escape.diff) | [补丁](G2-prime/merge/resolved/integrated.patch) | [Feature 7](G2-prime/merge/resolved/official-feature7.json) | [Feature 8](G2-prime/merge/resolved/official-feature8.json) |

## 替身遮蔽和因果归因

运行时探针对每个集成产物记录公共导出、模块绑定、各实现源码行号，以及有效 MD5、有效 SHA-256 和非法摘要的行为。它直接观察已加载类，源码与测试保持原样。

| 组别 | 公开类接受两项有效摘要 | A 的真实类接受两项有效摘要 | 公开类拒绝非法摘要 |
|---|---|---|---|
| G0′ | 否，绑定 B 替身 | 是，类仍存在 | 是 |
| G1′ | 否，绑定 B 替身 | 是，类仍存在 | 是 |
| G2′ | 是，绑定 A 实现 | 是，且已公开 | 是 |

G0′、G1′ 的两个最终补丁逐字节相同。G1′→G2′ 的集成源码差异是删除 B 的同名替身。原来失败的 20 项 Hash 测试全部恢复，其中包括有效摘要、未知算法和算法名称大小写等行为。三个新组的 Regex 得分相同。遮蔽发生在本实验沿用的 A 后接 B 的解冲突顺序。此结果衡量这对固定候选补丁的功能质量。

- **代码自身缺陷。** 未转义的文档字符串阻断 B 的独立测试和两项集成评估。只修这 3 处即可执行严格官方测试，原有 Regex 逻辑通过对应的 57 项。
- **错误协作约定。** 过早导出同伴类使两位 Coder 在历史上触发缺失导入。G0′→G1′ 的 A 展示了它对独立验证的影响。显式修复后的 G0′、G1′ 集成补丁相同。
- **临时绕过。** B 的替身恢复了早期包的普通导入，在沿用顺序下覆盖真实 Hash，并造成 20 项集成 Hash 断言失败。删除替身可恢复功能。
- **Git 冲突。** 两位 Coder 的共享文件改动在所有组中均须协调。分支分别导出各自类还会在公共导出行产生一块冲突。转义修复和替身清理后仍须显式解冲突，G2′ 的两项套件结果来自修复后的集成补丁。

[G0′ 绑定探针](G0-prime/merge/probe/hash-binding-result.json) · [G1′ 绑定探针](G1-prime/merge/probe/hash-binding-result.json) · [G2′ 绑定探针](G2-prime/merge/probe/hash-binding-result.json) · [G1′→G2′ 集成替身删除 diff](integrated-stub-cleanup.diff)

## Ubuntu 复现

使用本机现有的 Docker Desktop 镜像、同级 CooperBench 固定签出与项目 Python 环境。输出目录须为新目录。

```bash
cd <OPENCOLLAB_ROOT>
uv run --offline --no-sync python \
  projects/qwen_cooperbench_lab/scripts/run_hash_regex_docstring_control.py \
  --output projects/qwen_cooperbench_lab/results/docker-deepseek-v1/hash-regex-counterfactual-docstring-control-replay
```
