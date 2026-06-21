# 竞品 / 相邻项目尽调：veridrop & api-relay-audit

> 评估时间：2026-06（基于当日浅克隆的快照）
> 评估方式：静态源码阅读（**未运行任何代码**）+ 双 agent 独立调研 + 关键事实人工抽查
> 目的：判断 model-verifier 是否可由现成开源项目**替代或直接引用**，从而无需自研

## TL;DR

- **两者都不能开箱替代 model-verifier。** 继续以自研 model-verifier 为验真核心。
- **veridrop**：同品类黑盒模型验真器（直接竞品），代码扎实，许可证 `AGPL-3.0-or-later` 与我们兼容。价值在于**库级选择性引用**其最强信号探针（`thinking_signature` 加密级验真、`long_context` needle），而非整体替换。
- **api-relay-audit**：目标**正交**——relay 链路**篡改安全审计**，不是模型能力验真；许可证 `AGPL-3.0-only` 与我们 `or-later` 有摩擦、且无 PyPI 包。建议 **clean-room 借鉴**其注入/指纹思路，不直接拷代码。

## 方法与免责

- 仅静态阅读 `/tmp/eval-veridrop`、`/tmp/eval-api-relay-audit` 的浅克隆快照。**未执行任何代码、未安装依赖、未跑测试。**
- 两个 repo 均含面向人/AI-agent 的文档（veridrop 的 DESIGN.md/SEO 文案；api-relay-audit 的 `FOR_JOHN.md`、`SKILL.md`）。调研**未发现针对 AI 的注入/操纵企图**，但本结论基于静态阅读——**任何代码引入前必须做正式安全审计并在 sandbox 中运行**。

## veridrop（canarybyte/veridrop）

- **定位**：AI 中转站「真伪 + 能力 + 协议合规」黑盒检测器。给 `base_url + api_key + model`，跑探针与官方基线对比，加权打分 + verdict + critical 一票否决。**与 model-verifier 同品类（直接竞品）。**
- **技术栈 / 可引用性**：Python ≥3.10，httpx + pydantic v2 + typer，可选 FastAPI Web。发行包名 `relay-detector`（import `relay_detector`），`core`/`protocols` 与 Web 解耦，**可库级引用**；但**未发布 PyPI**，version `0.1.0`，git 历史浅（单 commit）。
- **与 model-verifier 的覆盖对比**：
  - 重叠：身份自述、行为指纹、协议合规、stream/non-stream 一致性、用量/计费指纹、稳定性。
  - **额外强项（高价值）**：`thinking_signature`（Anthropic 服务端签名验真，中转站无法伪造；**仅 Anthropic**）、`long_context` needle（抓「宣传 1M 实际给 200k」）、OpenAI 响应残留 anthropic usage 字段直判「换芯」。→ **已抽查确认为真实实现**（`protocols/anthropic/detectors/thinking_signature.py` ~163 行，非空壳；`detectors/` 下同名文件为 re-export shim）。
  - 缺 / 弱：**无提示注入抗性探针**；**Web 层无 SSRF 防护**（与我们已修复的 `run_verification` SSRF 同类风险）；作者自承 OpenAI/Gemini 侧只到协议/行为级，难区分高配真品 vs 低配伪装。
- **许可证**：`AGPL-3.0-or-later`（pyproject + README 一致，已核实）→ **与我们完全兼容**。
- **成熟度**：约 1.15 万行真实 src，测试用 respx 模拟「假中转站」响应、真测核心逻辑；DESIGN.md 与源码互相引用、自洽。早期但工程化扎实。
- **红旗**：Web 层无 SSRF；运营强营销取向（求 star / 红黑榜 / SEO / CHANGELOG 提及未入树的访客画像脚本）；单 commit 浅历史、未沉淀。

## api-relay-audit（toby-bridges/api-relay-audit）

- **定位**：本地运行、单文件零依赖的 relay **篡改审计**工具——验证中转站是否在请求/响应链路上做手脚，输出 Markdown 报告 + `LOW/MEDIUM/HIGH` 评级。**模型替换只是其中一维，核心是安全/完整性审计，不是能力验真。**
- **技术栈 / 可引用性**：Python3 stdlib + httpx（模块版）。`audit.py` 单文件 267KB 是 `scripts/build-standalone.py` 从 `api_relay_audit/` 自动 bundle 的产物（有 parity 测试强制「提交产物 == 生成器输出」），**非人工堆砌**。**无 pyproject/PyPI**，主要作为 CLI 脚本使用；作为库需 vendoring 源码。VERSION `2.3.0`。
- **与 model-verifier 的覆盖对比**：
  - 重叠：身份替换检测、注入/越狱抗性、稳定性（延迟方差）、协议/用量指纹（owned_by、token delta、SSE 不变量、通道指纹）、三态 verdict（含 `inconclusive` 永不当 `clean`）。
  - **额外**：供应链 typosquat（包名改写）、错误响应**凭证泄漏**检测、SSE 流级完整性、Web3 钱包注入探针、基础设施/框架指纹。
  - 缺：**无指令遵循/推理/代码能力打分**；**无「网关是否真在服务所声称模型」的正向 verdict**。
- **许可证**：`AGPL-3.0-only`（NOTICE + CITATION.cff + README 一致，已核实）→ **与我们 `or-later` 有措辞冲突**：only 代码不能被再分发为 or-later，引入需逐文件保留 only 标注并调整整体许可声明。
- **成熟度**：高。约 4.7k 行模块 + 754 个 `test_*` 函数、真测核心逻辑；文档与实现一致；有 release 与版本同步测试。
- **红旗**：AGPL-only 法务摩擦；`curl -sk` 静默跳过 TLS 校验（审计自签名 relay 的有意设计，复用其 client 时需注意）；`deploy/deploy-nas.sh` 密码走 CLI 参数 + `StrictHostKeyChecking=no`；威胁模型依赖两篇 2026 arXiv 文献（未独立核实）。

## 对比速览

| 维度 | veridrop | api-relay-audit | model-verifier（我们） |
| --- | --- | --- | --- |
| 本质 | 同品类模型验真器 | relay 篡改安全审计（正交） | 模型验真器 |
| 覆盖我们核心能力探针 | 部分（缺注入抗性） | 否（无能力打分/正向 verdict） | — |
| 杀手锏 | thinking_signature / long_context | typosquat / 凭证泄漏 / SSE 完整性 | 能力探针族 + verdict |
| 可引用性 | 库级可引用，未发 PyPI | 需 vendoring，无 PyPI | — |
| 许可证 | AGPL-3.0-**or-later**（兼容） | AGPL-3.0-**only**（有摩擦） | AGPL-3.0-or-later |
| 主要缺口 | Web 层无 SSRF；无注入探针 | 目标不符；AGPL-only | — |
| 替代性结论 | 可部分引用，不可整体替代 | 不可替代，仅 clean-room 借鉴 | 维持自研核心 |

## 建议

1. **继续以自研 model-verifier 为验真核心，不停自研。** 没有「拉过来直接用就不必自研」的现成方案。
2. **从 veridrop 按 AGPL 引入/借鉴 `thinking_signature` + `long_context`**：这是黑盒验真里最难自研、信号最强的部分，许可证零摩擦（保留版权/许可声明即可）。
3. **api-relay-audit 走 clean-room 借鉴**（身份替换检测、token-delta 注入、SSE 不变量、`inconclusive` 永不当 `clean` 的评级纪律），借思路而非拷代码，规避 AGPL-only。
4. **落地前置**：① 许可证决策过法务（尤其 api-relay-audit 的 only）；② 引入任何代码前做正式安全审计并在 sandbox 运行；③ 不要照搬 veridrop 的 Web 层（SSRF 缺口）。

## 后续待办

- [ ] 决策：是否引入 / 借鉴 veridrop 的 `thinking_signature`、`long_context`
- [ ] 法务确认 AGPL-3.0-only 引入边界
- [ ] （若引入）对应代码的安全审计 + sandbox 验证
- [ ] 评估为 model-verifier 补「提示注入抗性」之外的协议/用量指纹增强
