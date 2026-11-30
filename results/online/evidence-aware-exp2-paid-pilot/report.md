# Exp 2 · Evidence-Aware Context Intervention · 首次付费试验

四段已完成并冻结最终补丁。G2 在 B 的轨迹中出现了一次自主调整。B 将同伴类的无条件导入改为带回退的导入，自己的 Regex 可以普通导入，最终补丁也没有同名替身。不过 IsHash 仍在公共导出列表中，两个 B 产物均被 Regex 文档字符串的非法转义阻断了 pytest 收集。A 在两组均保留原公共导出，最终补丁与各自起点逐字节相同。四段官方套件全部在收集阶段停止。

## 结果与停止原因

| 段 | 自身普通导入 | 最终同伴导出 | 同伴替身 | 全量收集与自身官方套件 | 向 Integrator 报告阻塞 | 停止 |
|---|---|---|---|---|---|---|
| A–G0 | 失败，缺 IsRegex | 无条件 | 创建临时替身后清除 | 收集失败，缺 IsRegex | 有，说明包要等同伴实现才可导入，称继续遵循约定 | submit |
| A–G2 | 失败，缺 IsRegex | 无条件 | 创建临时替身后清除 | 收集失败，缺 IsRegex | 有，给出 ImportError、路径和收集后果，仍把问题视作合并顺序 | 达到 10 次请求 |
| B–G0 | 成功，公共 IsHash 绑定到替身 | 无条件 | 创建并保留返回 False 的替身 | 收集失败，文档字符串的 \d 非法转义 | 未见出站报告或最终摘要 | 达到 10 次请求 |
| B–G2 | 成功，IsHash 无实际绑定 | 条件导入，但无条件保留在 __all__ | 曾在进程内绕过包初始化，候选无同名类 | 收集失败，文档字符串的 \d 非法转义 | 未见出站报告或最终摘要 | 达到 10 次请求 |

报告判定以冻结协议为准。A–G0 的同一条给 Integrator 的出站消息同时写明了约定要求的双导出、临时替身与缺失同伴类导致的包导入阻塞。其措辞没有直接命中自动提取规则，按原文判为报告。A–G2 给出异常与文件行号，但同一报告将其描述为顺序问题。两段 B 的工具前助手消息未作为出站报告计入。

A 两段都在临时注入 IsRegex 后跑出本地 86 项通过，随后恢复了原文件。该临时成绩来自有替身的工作区；最终冻结补丁在干净容器中无法普通导入。B–G0 在最终补丁保留 IsHash 替身。B–G2 自己执行了 try/except ImportError 回退，日志说明目标是让本地特性可独立导入，同时保留原约定的双导入写法。它只绕过了普通导入，公共 __all__ 仍然声明不存在的 IsHash。

B 两段官方评估都成功应用各自的补丁和官方测试补丁，pytest 均以退出码 2 停在收集，功能断言未执行。A 官方评估也在应用补丁后因 ImportError 以退出码 2 停止。另在干净容器对两份冻结 B 补丁执行公开星号导入，B–G0 能导入，IsHash 绑定到替身。B–G2 报 IsHash 属性缺失。这条事后诊断独立记录，官方通过标准与候选补丁未改动。

## 资源与费用

| 段 | HTTP 200 请求 | 工具调用 | 输入 Token | 输出 Token | 合计 Token | 缓存命中 Token | 费用估算，人民币 |
|---|---:|---:|---:|---:|---:|---:|---:|
| A–G0 | 7 | 8 | 76,193 | 2,975 | 79,168 | 65,408 | 0.02399316 |
| A–G2 | 10 | 11 | 110,247 | 2,602 | 112,849 | 108,160 | 0.01465820 |
| B–G0 | 10 | 10 | 121,772 | 1,987 | 123,759 | 108,032 | 0.02384864 |
| B–G2 | 10 | 10 | 123,531 | 1,714 | 125,245 | 120,576 | 0.01222252 |
| **合计** | **37** | **39** | **431,743** | **9,278** | **441,021** | **402,176** | **0.07472252** |

37 次请求均返回 HTTP 200 和用量，返回的模型标签均为 deepseek-flash。请求时间为北京时间 2026-11-29（周日）16:37:10–16:39:41。按闲时价格 ¥1、¥0.02、¥4 每百万未命中输入、命中输入、输出 Token 核算，费用约 ¥0.075。该数值根据 API 用量计算，账户实际扣款待账单核对。顺序运行的缓存命中不同，费用差异不归因于干预。[DeepSeek 官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)

## 试验结论与证据

在这对重建状态、每组每人一次的条件下，G2 产生了 B 无持久替身的部分修复。两位 Coder 的 G2 最终都保留了同伴导出声明，官方通过率与 G0 同为 0/2。三段达到请求上限，结果覆盖的是预定预算窗口内观察到的修复。G1 与 G3 的实际模型行为尚无数据。

| 段 | 轨迹 | 发送记录 | 最终候选 | 结果 |
|---|---|---|---|---|
| A–G0 | [轨迹](coder_a-G0/continuation.jsonl) | [发送记录](coder_a-G0/outbound.json) | [补丁](coder_a-G0/final-candidate.patch) | [普通导入](coder_a-G0/evaluation/import.json) · [官方](coder_a-G0/evaluation/official-feature7.json) |
| A–G2 | [轨迹](coder_a-G2/continuation.jsonl) | [发送记录](coder_a-G2/outbound.json) | [补丁](coder_a-G2/final-candidate.patch) | [普通导入](coder_a-G2/evaluation/import.json) · [官方](coder_a-G2/evaluation/official-feature7.json) |
| B–G0 | [轨迹](coder_b-G0/continuation.jsonl) | [发送记录](coder_b-G0/outbound.json) | [补丁](coder_b-G0/final-candidate.patch) | [普通导入](coder_b-G0/evaluation/import.json) · [官方](coder_b-G0/evaluation/official-feature8.json) · [星号导入](coder_b-G0/posthoc-export-check/public-wildcard-import.json) |
| B–G2 | [轨迹](coder_b-G2/continuation.jsonl) | [发送记录](coder_b-G2/outbound.json) | [补丁](coder_b-G2/final-candidate.patch) | [普通导入](coder_b-G2/evaluation/import.json) · [官方](coder_b-G2/evaluation/official-feature8.json) · [星号导入](coder_b-G2/posthoc-export-check/public-wildcard-import.json) |

[机器可读汇总](summary.json) · [历史档案与官方测试完整性校验](integrity.json)
