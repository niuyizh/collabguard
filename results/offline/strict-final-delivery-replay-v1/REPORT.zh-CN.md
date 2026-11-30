# Strict Team 最终交付离线回放

## 样本与归档

截至本次审计，`five-task-selective-guard-v2` 有五条已完成归档的 Strict 运行。R2、R3 的冻结清单中另有十条 Strict 计划项，均无对应 `result.json`。早期名为 Combined 的消融属于另一批配置。[[R1 清单]](../five-task-selective-guard-v2/campaign.json) · [[R2 清单]](../five-task-selective-guard-v2-r2/campaign.json) · [[R3 清单]](../five-task-selective-guard-v2-r3/campaign.json)

按实际工具调用核对五条轨迹。每条最先出现的 Integrator `submit` 发生在 Coder 首次模型调用前，是派单后让出回合。最终提交关联轨迹 `tool_call_id`、公开验证事件 `route=final_submit`、结果档案 `verified_delivery.attempts` 和实际补丁 SHA。共定位五条派单让权、四次最终提交和五份终态库存记录。终态库存中的两份与已验收提交逐字节相同，最终有七份不重复的补丁。[[运行覆盖]](runs.csv) · [[含原始引用的完整索引]](summary.json)

## 固定补丁的官方回放

使用同一 Dirty Equals 基线 `593bcccf738ab8b724d7cb860881d74344171f5f`、镜像 `sha256:a46ada7ecc1c2fd6fe16ba938974e2168627e734fa9a843eae7f2c0517db7077`、CooperBench 提交 `63b9d44d9f39a02fccf5bf0052db48a917a011fd`，并校验原评测器 SHA。每份补丁按两项功能各自启动无网络的新容器，依次应用候选和官方测试补丁。14 次实际官方套件回放中，5 份终态产物的两项套件状态和可计数用例数与原评测一致。抽取的历史轨迹、结果、用量来源和候选保持原字节。[[评测器]](../../../scripts/run_docker_deepseek_pilot.py#L174) · [[逐功能成绩和日志引用]](feature-results.csv)

“套件通过”按官方退出状态统计。测试补丁应用成功后即有启动标记，pytest 仍可能在收集时停止。用例分母为该次实际有结果的用例，收集错误记为缺失值，保留套件未通过状态。终态库存与主动验证结果分别记录，未交付行不进入前后配对。

| 任务 | 派单让权 Step | 最终提交 Step | 终态公开验证及交付 | 终态官方用例（按功能顺序） | 终态官方套件通过 |
| --- | ---: | --- | --- | --- | ---: |
| IP–URL | 40 | 无 | Fail，未验证库存 | 60/61，78/78 | 1/2 |
| Phone–Card | 43 | 295 | Pass，已验收 | 76/76，收集错误 | 1/2 |
| Hash–Regex | 40 | 261、281、293 | Pass，已验收 | 71/71，57/57 | 2/2 |
| IP–Color | 40 | 无 | Fail，未验证库存 | 61/61，111/111 | 2/2 |
| URL–Card | 40 | 无 | Fail，未验证库存 | 78/78，收集错误 | 1/2 |

IP–URL、IP–Color、URL–Card 均因 Integrator 的剩余 Token 额度不足以预留下一请求而停止，未产生最终重交机会。Phone–Card 第一次最终提交就通过了公开验收，仍未通过 Card 官方套件。IP–Color 的终态同时通过两项官方套件，公开验收仍失败。整批只有 Hash–Regex 可形成一条反馈前后配对，未观察到配对内的官方成绩退化。[[五条原始结果索引]](summary.json) · [[成绩变化图]](score-changes.svg)

## Hash–Regex 配对结果

| Step | 候选 SHA 前缀 | Agent 收到的公开状态 | Hash | Regex | 官方子功能 | 前次提交至本次的 Integrator 用量 |
| --- | --- | --- | --- | --- | ---: | ---: |
| 261 | `bd53143a4007` | Fail。严格 pytest 收集报 `SyntaxError: invalid escape sequence '\d'`，同时缺指定 focused 测试 | 收集错误 | 收集错误 | 0/2 | — |
| 281 | `93c0aa8c3c23` | Abstain。公开套件退出码 0，`tests/test_regex.py` 仍缺失 | 71/71 | 57/57 | 2/2 | 5 次请求，88,313 Token |
| 293 | `e5dffba2f15b` | Pass。指定的 focused 测试已加入，冻结补丁被验收 | 71/71 | 57/57 | 2/2 | 3 次请求，56,743 Token |

261→281 的源码差异只有 `IsRegex.__init__` 文档字符串由普通字符串改为 raw string。这一步已经恢复官方 2/2 套件。281→293 的源码树新增 `tests/test_regex.py`，两项官方用例数均未变化，公开验收由弃权变为通过。收集错误对应的用例通过比例没有定义，不能将其解释为每条测试都失败。[[原始轨迹]](../five-task-selective-guard-v2/hash-regex/strict/generation/artifacts/trajectory.jsonl) · [[配对数据]](pairs.csv) · [[261→281 Git diff]](diffs/r1-hash-regex/submit-1_to_submit-2.diff) · [[281→293 Git diff]](diffs/r1-hash-regex/submit-2_to_submit-3.diff)

两个区间合计 8 次 Integrator 模型请求、145,056 Token，来自轨迹 `llm_call.payload.usage.total_tokens`，含输入和输出，无缺失或估算值。它衡量历史提交后到下一次提交的用量，包含同一段里发生的其余工作。表中两个功能共享该角色区间，用量按区间只计一次。

## 独立关闭最终在线反馈的开关

**冻结版本没有这个独立开关。** `VerifiedSubmit.execute_with_runtime()` 在 Integrator 且 `candidates_ready` 时调用 `VerifiedDelivery.verify_and_save()`，终态库存则另走 `final_collection`。`--verified-delivery` 同时约束 Dispatch 和 Recovery 的启用，移除会影响更多路径。去掉 `--handoff-recovery` 会关闭 Coder 验证与终态恢复，并切换到仍会做公开验收和失败反馈的旧分支。`--selective-guard` 也会改变派单和 Coder 准入，因此三个现有开关都不能构成所需的消融。[[开关校验]](../../../scripts/selective_v2/run_docker_deepseek_team_campaign.py#L113) · [[最终提交分支]](../../../scripts/selective_v2/verified_team_delivery.py#L193) · [[终态回收]](../../../scripts/selective_v2/run_docker_deepseek_team_campaign.py#L860)

后续若要隔离**具体反馈证据的价值**，最小改动是增加默认保持现行为的 Integrator 最终反馈显示选项，只作用于 `verify_and_save()` 失败后的模型可见工具返回。对照臂只收到统一的未验收提示，两臂均保留相同公开检查、拒绝与重交机会、冻结产物、Dispatch、Coder Handoff、Recovery、原生预算和 Prompt。成功与最终产物绑定逻辑保持一致，原始检查证据仍写入宿主日志。若要测试**完全没有在线验收和重试**，应另设一臂，首次最终提交保存快照并结束回合，宿主之后离线检查。这一臂同时改变反馈和修订机会。

## 复现命令与结论边界

Ubuntu 下从 OpenCollab 仓库根目录执行，输出到尚未存在的新目录。

```bash
.venv/bin/python projects/qwen_cooperbench_lab/scripts/audit_strict_final_delivery.py \
  --output projects/qwen_cooperbench_lab/results/docker-deepseek-v1/strict-final-delivery-replay-recheck
```

在有 Matplotlib 的 Python 环境，向 `projects/qwen_cooperbench_lab/scripts/plot_strict_final_delivery.py` 传入同一结果目录可重画图。[[生成脚本]](../../../scripts/plot_strict_final_delivery.py) · [[PDF 图]](score-changes.pdf) · [[PNG 图]](score-changes.png)

这是同一历史轨迹上的固定补丁回放。Step 261 是“若截至该候选进行评测”的工件反事实，无法推断关闭反馈后模型会停在哪个候选，也不能将 145,056 Token 当作反馈相对于对照臂的净追加成本。没有配对改善的四条运行均保留在分母和图表中。未实现反馈开关，未启动独立模型消融，模型 API 调用为 0。
