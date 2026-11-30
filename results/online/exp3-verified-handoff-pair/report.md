# Exp 3 · Verified Handoff with Executable Feedback

两段均完成，并从同一份 B–G2 已冻结工作区和会话发出字节相同的首请求。两段模型都未使用 submit 或 HANDOFF，在第 5 次请求发出前触发累计 Token 预留保护。随后宿主自动收集实际发生：Baseline 接收候选，Verified Handoff 拒收。这个配对验证了实际交付入口的拦截，模型收到反馈后能否修正仍无付费观测。

## 项目接入与零成本测试

Guard 由项目 runner 的 --handoff-guard-contract 启用，复用 VerifiedSubmit、Handoff.deliver 和 StagedTeam.settle。没有改动 OpenCollab 核心。Guard 的判定身份包括角色、补丁 SHA-256、基线提交、合同版本、校验器源码哈希和 Docker 镜像 ID。显式/自动提交在发送 Git 对象前验同一提交，临时候选验证宿主即将复制的补丁字节。失败原件仅保存到审计目录，当前候选不进入可集成库存。基础设施异常记录为弃权，与明确的代码缺陷区分，弃权状态保留在交付记录中。

零 API 的真实接入测试使用两座 Docker 工作区和模拟模型。先确认坏候选在显式交接、自动读取提交、临时候选三条入口都未写入 Integrator 的 Git 引用或候选文件。模拟模型收到公开导入与 pytest 失败证据，再使用归档正例重交，验证实际 Git 引用已到达、复制的补丁哈希匹配且可应用。修改正例后生成新校验身份并被拒收。关闭 Guard 后，同一修改可正常沿旧路径进入临时库存。缺失镜像的测试产生弃权。模拟自动应用既有正例只用于接入测试，付费两段均由模型自己决定代码改动。

[零成本接入证据](../../offline/exp3-offline-integration-verified/result.json) · [接入决策日志](../../offline/exp3-offline-integration-verified/admission/events.json) · [模拟模型轨迹](../../offline/exp3-offline-integration-verified/mock-model/continuation.jsonl)

从 OpenCollab 根目录复现离线测试，输出使用新目录。

```bash
uv run --offline --no-sync python projects/qwen_cooperbench_lab/scripts/run_exp3_verified_handoff.py \
  --offline-test --output projects/qwen_cooperbench_lab/results/docker-deepseek-v1/exp3-offline-replay
```

## 付费配对结果

| 指标 | Baseline | Verified Handoff |
|---|---|---|
| 模型主动尝试交付 | 0 | 0 |
| 宿主自动收集 | 已执行，补丁实际进入 Integrator 工作区 | 已执行，实际拒收，未生成可集成条目 |
| 缺陷检测 | 事后审计发现公共导出不一致，未参与准入 | 实时准入检出公共导出不一致及公开测试收集失败 |
| 可执行反馈返回给该模型 | 未触发 | 未触发，拒收发生在模型停止后 |
| 自主修复公共导出 | 否，`__all__` 仍声明没有绑定的同伴类 | 否，同一缺陷保留 |
| 自主修复测试收集 | 是，模型修正 Regex 构造器文档字符串的转义 | 否，最终补丁与起点逐字节相同 |
| 复验后成功交付 | 未启用 Guard，宿主正常接收 | 否，最终自动准入明确失败 |
| CooperBench Feature 8 | **57 项通过** | **收集失败**，文档字符串非法转义，退出 2 |
| 真实准入耗时 | 未启用 | 8.906 秒 |
| 独立审计耗时 | 15.362 秒 | 8.809 秒 |
| 停止原因 | Token 预留上限 | Token 预留上限 |

Baseline 最终交付的补丁通过自身官方套件，但普通导入成功后仍有公共星号导入缺陷，事后使用相同 Guard 会判定拒收。Verified Handoff 的阻断真实发生于自动收集环节。两段在模型停止前都没有收到 Guard 反馈，所以不能把 Baseline 的收集修复或 Verified Handoff 的未修复归因于反馈机制。

## 预算、成本与停止

| 段 | 模型请求 | 工具调用 | 输入 Token | 输出 Token | 合计 Token | 缓存命中 Token | 费用估算 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 4 | 4 | 59,321 | 571 | 59,892 | 46,208 | ¥0.01632116 |
| Verified Handoff | 4 | 4 | 59,530 | 396 | 59,926 | 58,624 | ¥0.00366248 |
| 合计 | 8 | 8 | 118,851 | 967 | 119,818 | 104,832 | **¥0.01998364** |

两段均沿用最多 6 次请求、120,000 累计 Token、每次最多 2,048 输出 Token。原续接驱动在请求发出前按序列化 UTF-8 字节数、模板余量和输出上限保守预留。第 5 次需预留 64,066 / 64,626 Token，与已用量相加分别为 123,958 / 124,552，超过各段的累计上限。两段各只有 4 次已发请求，全部 HTTP 200，用量完整。按周日闲时价格计算以上费用，实际扣款以账单为准。[DeepSeek 官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)

## 原始证据

| 内容 | Baseline | Verified Handoff |
|---|---|---|
| 完整模型与工具轨迹 | [轨迹](baseline/continuation.jsonl) | [轨迹](verified/continuation.jsonl) |
| 首请求 | [请求](baseline/first-request.json) | [请求](verified/first-request.json) |
| 最终冻结补丁 | [补丁](baseline/final-candidate.patch) | [补丁](verified/final-candidate.patch) |
| 宿主公开证据 | [审计](baseline/audit/events.json) | [实际拒收](verified/admission/events.json) |
| 官方最终评估 | [日志](baseline/evaluation/official-feature8.json) | [日志](verified/evaluation/official-feature8.json) |

[共同起点补丁](../evidence-aware-exp2-paid-pilot/coder_b-G2/final-candidate.patch) · [两段机器结果](summary.json) · [历史档案与测试完整性](integrity.json)

官方测试在模型停止并冻结候选后执行。本轮完成且仅执行获准的两段付费运行。
