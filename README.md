# help-me-read-papers

> 一个 **可靠性优先** 的单篇论文精读 agent 流水线，跑在 Claude Code 上。
>
> 输入一篇 PDF，输出一篇带脚注的中文叙事型「带读」文章。**最终带读里出现的每个事实性论断，都能 trace 回原文的 章节 + 页码 + 逐字引用**。

---

## 这个项目解决什么问题

LLM 总结论文时最容易出两种事故：
1. **张冠李戴**：把别人的工作说成本文作者的；把"约 30%"说成"恰好 30%"。
2. **凭空发挥**：写出原文里根本没有的细节，看起来言之凿凿。

这两类幻觉在普通"用 LLM 读论文"的场景里几乎无法被发现，因为读者自己也没读过原文。

本项目的核心思路是把 reading 拆成 **多 agent 协作 + 强制 grounding + 多层核验** 的流水线，让最终输出里的每条论断都**有据可查**——不是给个 page reference 这种弱锚点，而是 **section + page + 一段必须在原文里能 fuzzy-match 上的 verbatim quote**。

如果某条 claim 通不过 grounding，就被砍掉（最多给一次 revise 机会）。如果合成阶段的 agent 私自添加了 judge 没批的内容，post-synthesis 的 Python 校验会拦住。

```
传统总结：     LLM 一遍 → 输出           (黑盒，幻觉无法发现)
本项目：       Plan → 双 reader → 多重核验 → 合成 → 再核验 → 输出 (每条论断可追溯)
```

---

## 核心特性

- **双 reader 交叉验证**：两个独立 reader 各读一遍同一篇 paper（同一份计划），两边的结论交叉比对——重复 = 高置信度，冲突 = 触发回原文重核，单方独有 = 中置信度。
- **强制原文锚点**：reader 输出每条 claim 必须附带 `{section, page, quote}` 三元组；quote 必须是原文 verbatim，不许改写。
- **五道防线**：reader 自报锚点 → Python fuzzy match 校验 → LLM 语义/voice 校验 → judge 交叉验证 → synthesizer 输出后回扫。任何一关失守都拦得住下游。
- **叙事型中文带读**：最终输出不是结构化笔记，而是一篇能直接读、像有人在陪你讲解的文章；每条事实带脚注。
- **HITL 可选**：默认在 plan 阶段暂停一次让用户调整方向，最后进 Q&A 模式支持追问；`--auto` 一键全自动。
- **完整存档**：每次 run 都把 plan / reader 各自产物 / verifier 判决 / judge 结论 / 最终带读全留在文件系统，方便复盘与 resume。
- **Claude Code 原生**：作为 slash command + subagent 跑，不另起服务。

---

## 五道防线（防幻觉机制）

```
1. Reader 自报锚点
   每条 claim 强制带 {section, page, verbatim quote}
   不带锚点的 claim 直接丢弃
        ↓
2. Python 锚点存在性校验  (verify_anchors.py)
   rapidfuzz 在原文里 fuzzy match 这条 quote，阈值 ≥ 90
   找不到 → 该 claim 进 revise loop（带 best_candidate 提示给 reader）
        ↓
3. LLM 语义一致性 + voice 校验  (verifier subagent)
   - 过度泛化？("约 30%" 被说成 "恰好 30%")
   - 张冠李戴？(把引用他人的话当作本文结论)
        ↓
4. 交叉验证  (judge subagent)
   两个 reader 都提到 → high confidence
   两个 reader 互相冲突 → judge 回原文裁定
   单方独有 → medium confidence
        ↓
5. Synthesizer 输出回扫  (verify_final.py)
   每条脚注 quote 必须同时在 paper.md 和 judge.json 里 fuzzy 匹配
   否则反馈给 synthesizer 重写一次；再失败则中止并标 final.UNVERIFIED.md
```

**只要这条链不绕过，最终带读里出现的每个论断都能 trace 到原文位置。**

---

## 架构总览

```
/read-paper <pdf>
  │
  ├─ tools/parse_pdf.py        Marker → paper.md + structure.json
  │
  ├─ planner subagent          plan.json (3-5 directions + 5-10 questions + must_ground 清单)
  │
  ├─ [PAUSE 1] (默认开)         用户用自然语言调整 plan
  │
  ├─ reader_a │ reader_b       并行精读，各产 claims.json (带锚点)
  │  │           │
  │  ▼           ▼
  ├─ verify_anchors.py × 2     Python fuzzy match
  │
  ├─ verifier_a │ verifier_b   并行语义校验 → verdict.json
  │
  ├─ Revise loop (≤1 轮)       失败 claim → 重写 → 再校验 → 仍失败则 drop
  │
  ├─ judge subagent            cross-validate → judge.json (agreed/unique/conflicts + coverage)
  │
  ├─ [覆盖度检查]               若有未覆盖的 direction 则告警让用户决定
  │
  ├─ [PAUSE 2] (--pause claims) 用户给 synthesizer 强调点
  │
  ├─ synthesizer subagent      写中文叙事型带读 → final.md (每论断带脚注)
  │
  ├─ verify_final.py           回扫脚注，挡 synth 幻觉
  │
  ├─ archive_run.py            manifest + 全局 runs/index.md
  │
  └─ [PAUSE 3 / Q&A] (默认开)   读完支持追问，主控直接 Read 文件回答
```

完整设计文档：`docs/superpowers/specs/2026-04-29-help-me-read-papers-design.md`
实施计划：`docs/superpowers/plans/2026-04-29-help-me-read-papers.md`

---

## 快速开始

### 0. 前置要求

- **Python 3.11+**
- **Claude Code**（建议 Opus 4.7 1M context；论文超长时 1M context 是"全文进 prompt"策略的前提）
- 大约 1.5GB 磁盘空间（Marker 模型 ~1GB + 你的 paper 缓存）

### 1. 安装依赖

在项目根目录：

```bash
python3 -m pip install -e ".[dev]"
```

> 如果你的 PATH 里没裸 `pip`，必须用 `python3 -m pip`。
> macOS 默认 Python 通常不暴露 `pip` 这个名字。

依赖项：`marker-pdf`、`rapidfuzz`、`pydantic`、`pymupdf`、`pytest`。Marker 会顺带拉一坨 ML 依赖（surya-ocr / transformers / scikit-learn 等），首次安装大约 1.5-2 GB。

### 2. 预热 Marker 模型（首次运行必须）

Marker 第一次跑会下载 ~1GB 的模型权重，建议先离线下完，避免 pipeline 第一次跑卡住：

```bash
python3 -c "from marker.models import create_model_dict; create_model_dict()"
```

### 3. 启动 Claude Code 在项目目录

```bash
cd /path/to/help_me_read_papers
claude
```

或在 IDE 里把这个目录作为项目根。`.claude/` 目录是按工作目录发现的，进错目录就拿不到 `/read-paper`。

### 4. 验证 slash command 已识别

启动后输入 `/`，自动补全里应该看到 `read-paper`。或者直接运行（会失败但能确认命令存在）：

```
/read-paper --help
```

---

## 使用指南

### 最简用法

```
/read-paper /path/to/paper.pdf
```

默认行为（**standard 模式**）：

1. 解析 PDF，跑 planner
2. ⏸ 在 plan 出来后暂停，给你看 directions / questions，你可以用中文说"删 D2、加方向 X"，主控会更新 plan.json
3. 双 reader → verify → judge → synthesizer 全跑完
4. 把最终带读路径吐给你
5. ⏸ 进 Q&A 模式，可继续追问；`/exit` 离开

### 模式开关

| 命令 | Pause 1 | Pause 2 | Q&A | 适用场景 |
|---|---|---|---|---|
| `/read-paper paper.pdf` | ✅ | ❌ | ✅ | 单篇精读，最常用 |
| `/read-paper paper.pdf --auto` | ❌ | ❌ | ❌ | 批处理多篇 / CI |
| `/read-paper paper.pdf --pause claims` | ✅ | ✅ | ✅ | 想审中间产物再合成 |
| `/read-paper paper.pdf --no-qa` | ✅ | ❌ | ❌ | 只要带读，不追问 |
| `/read-paper paper.pdf --mode heavy` | ✅ | ✅ | ✅ | 全程把控 |

### 中断与续跑

如果中途 Ctrl-C 了，所有中间产物都在 `runs/<slug>-<ts>/`：

```
/read-paper --resume <slug>-<ts>
```

主控会读 `manifest.json`，跳过已完成的 stage，从断点继续。

### Pause 1 怎么编辑 plan

直接用自然语言对话，不要进 `$EDITOR`：

```
你: /read-paper foo.pdf
[planner 跑完，主控展示 plan]
主控: Plan looks good? You can edit it ...

你: D2 这个方向不重要，删掉。再加一个 D6:
   "MoE 路由的负载均衡是否真的影响推理延迟"
   挂到 questions Q5, Q6 里
   
[主控更新 plan.json，再展示一遍]
你: looks good
[继续 reader 阶段]
```

主控会保留 `plan.original.json` 作为对照。

### Q&A 模式

带读交付后默认进入 Q&A，主控保留 workspace 上下文：

```
主控: Q&A 模式 — 问任何关于这篇论文的问题，/exit 离开。

你: 第三节那个对比实验里，他们是不是没控制 batch size？

主控: [Read paper.md + judge.json] ...
作者在 §3.2 提到了 batch size = 256（[^4] 在 final.md 里也有），
但你提的"控制变量"问题——他们没有为不同 model size 分别调
batch size，这块我之前在带读里没展开 ...

你: /exit
```

---

## 输出说明

每次 run 都会在 `runs/<slug>-<ts>/` 留下完整的中间产物：

```
runs/
├── index.md                       # 全局历史索引（每次 run 一行）
└── attention-is-all-you-need-20260429-1530/
    ├── manifest.json              # 这次 run 的元数据 + 各 stage 完成状态
    ├── source.pdf                 # 原 PDF（拷贝）
    ├── parsed/
    │   ├── paper.md               # Marker 解析后的 markdown
    │   └── structure.json         # 章节树 + 页码映射
    ├── plan.json                  # planner 产物（pause 1 编辑后的）
    ├── plan.original.json         # planner 原始产物
    ├── reader_a/
    │   ├── claims.json            # 第一轮原始 claim
    │   ├── claims_anchored.json   # +Python 锚点校验
    │   ├── verdict.json           # 第一轮 verifier 判决
    │   ├── claims_revised.json    # （如有）revise 后产物
    │   ├── claims_revised_anchored.json
    │   ├── verdict_revised.json   # （如有）第二轮判决
    │   ├── claims_final.json      # 最终通过的合并集
    │   └── dropped.json           # 两轮都没过的 claim
    ├── reader_b/                  # 同 reader_a
    ├── judge.json                 # 交叉验证结果
    ├── final.md                   # 🎯 最终带读
    ├── verify_final_report.json   # 脚注回扫报告
    └── qa_session.md              # （如有）追问对话存档
```

`final.md` 长这样：

```markdown
# Attention Is All You Need 带读

> **TL;DR**: 提出 Transformer，用纯 self-attention 替代 RNN/CNN，并行训练 + 长距离建模都更优。
>
> **总评**: 这是开山之作。值得花 2-3 小时反复读。亮点在 ...

## 一、问题与背景
...

## 二、核心方法
作者用 self-attention 完全取代 recurrence[^1]，每个 attention 头能学到不同的依赖类型 ...

## 三、实验与结果
WMT 14 EN-DE 上达到 28.4 BLEU[^7]，比当时 SOTA 高 2 个点 ...

## 四、值得 push 的点 / 局限
...

---

## 锚点索引

[^1]: §3.1, p.3, "we eschew recurrence and instead rely entirely on..."
[^7]: §6.1, p.8, "Our model achieves a BLEU score of 28.4 on the..."
```

---

## 项目代码结构

```
help_me_read_papers/
├── .claude/
│   ├── agents/
│   │   ├── planner.md          # 列方向 + 必须 grounded 的 claim 类型
│   │   ├── reader.md           # 精读 + 强制锚点；含 revise mode
│   │   ├── verifier.md         # 语义 + voice 检查
│   │   ├── judge.md            # 双 reader 交叉验证
│   │   └── synthesizer.md      # 写中文叙事带读
│   ├── commands/
│   │   └── read-paper.md       # 主控 runbook（17 步 orchestration）
│   └── settings.json           # Bash 白名单（python3 -m tools.* 等）
├── tools/
│   ├── schema.py               # Pydantic 模型（所有产物的 JSON 契约）
│   ├── parse_pdf.py            # Marker + PyMuPDF fallback
│   ├── verify_anchors.py       # rapidfuzz 锚点存在性校验
│   ├── verify_final.py         # 脚注回扫（5th defense）
│   └── archive_run.py          # manifest + index 生成
├── tests/                      # pytest 套件，27 个单测
├── docs/
│   └── superpowers/
│       ├── specs/              # 设计文档
│       └── plans/              # 实施计划
├── runs/                       # 运行产物（gitignored）
├── pyproject.toml
├── .gitignore
└── README.md                   # 当前文件
```

---

## 子模块速查

### 5 个 subagent

| 名称 | 职责 | 输出 | Tools |
|---|---|---|---|
| `planner` | 列重点方向 + 必答问题 + must_ground 清单。**只做计划，不下结论** | `plan.json` | Read |
| `reader` | 精读单个 direction，每条 claim 带 verbatim quote。实例化两次（reader_a / reader_b） | `reader_<x>/claims.json` | Read, Grep |
| `verifier` | 对锚点已存在的 claim 做语义 + voice 检查 | `reader_<x>/verdict.json` | Read |
| `judge` | 配对两 reader 的 claim，分类 agreed/conflict/unique；冲突回原文裁定 | `judge.json` | Read |
| `synthesizer` | 用 judge.json 里的 claim 写中文叙事带读，每论断带脚注 | `final.md` | Read, Write |

### 4 个 Python 工具

| 名称 | 职责 | 何时跑 |
|---|---|---|
| `parse_pdf.py` | PDF → markdown + 章节/页码结构。Marker 主，PyMuPDF 兜底 | pipeline 入口 |
| `verify_anchors.py` | 用 rapidfuzz `partial_ratio` 检查 claim 的 quote 是否能在原文 fuzzy match 上（阈值 90） | reader 输出后 |
| `verify_final.py` | 抽 final.md 的脚注 quote，双向核验（必须同时在 paper.md 和 judge.json 里） | synthesizer 输出后 |
| `archive_run.py` | 生成 `manifest.json`（per-stage 完成状态 + artifacts）+ 追加 `runs/index.md` | pipeline 末尾 |

所有工具都有 CLI，可单独调用：

```bash
python3 -m tools.parse_pdf paper.pdf out_dir/
python3 -m tools.verify_anchors claims.json paper.md
python3 -m tools.verify_final final.md judge.json paper.md
python3 -m tools.archive_run runs/my-run/ --title "Paper Title"
```

---

## 测试

```bash
# 快测（无外部依赖，<1s）
python3 -m pytest -m 'not slow and not e2e'
# → 27 passed

# 完整测试套件（含 Marker 集成）
python3 -m pytest -m 'not e2e'
# → 27 passed + 1 slow（首次会下 Marker 模型）

# E2E smoke 测试（需要先放一个 fixture PDF）
cp /path/to/some-arxiv-paper.pdf tests/fixtures/papers/short.pdf
python3 -m pytest -m 'e2e and slow'
```

> **注意：** E2E smoke test 只覆盖 4 个 Python 工具的端到端串接，不调用 subagent。subagent 链路必须通过实际 `/read-paper` 命令在 Claude Code 里手测。

---

## 故障排查 / FAQ

### Q: `/read-paper` 没出现在自动补全里

A: 检查启动 Claude Code 时的 cwd 是不是项目根目录。`.claude/` 是按 cwd 发现的。

### Q: 跑 `parse_pdf.py` 卡在 Marker 加载

A: 第一次跑会下 ~1GB 模型。先用预热命令跑一次（见快速开始 §2），或把超时调长。

### Q: Marker 解析出来章节树为空

A: 论文可能没用 `## N Title` 这种带数字的章节标题。当前 `SECTION_RE` 只认 `## 1 Introduction` / `## 2.1 Method` 这种格式。如果章节是 `## Introduction`（无编号），sections 会是空的，但 paper.md 仍然完整。Reader 还能用 `Grep` 找内容，只是 page 锚点的精度可能差一点。后续可考虑放宽 regex。

### Q: Reader 大批量 claim 都被 drop 了

A: 几种可能：
1. **Marker 解析质量差** → 看 `parsed/paper.md` 是不是完整。试试切到 PyMuPDF 兜底（手动改 parse_pdf 的开关，或喂一个更标准的 PDF）。
2. **Plan 跑偏了** → pause 1 时人工调整 directions。
3. **Reader 的 quote 复制带了 OCR 错** → 看 `dropped.json` 里的 `best_candidate`，对比 reader 写的 quote 和 paper 实际原文。

如果 dropped > 50%，主控会主动停下问你是否继续。

### Q: 想换中文论文 / 长篇 survey

A: 当前 prompt 是按英文 conference paper 设计的。中文论文应该能跑（Marker 支持中文，rapidfuzz 也支持），但 reader 的"5-15 claims per direction"上限可能需要调；synthesizer 的语气模板也是按英文论文设计的。如果跑出来效果不对，第一步是看 `dropped.json` 和 `judge.coverage_report`。

### Q: 怎么把这个项目分发给别人用

A: 两种方式：
1. **作为独立 repo**：直接 clone，按 setup 步骤装依赖。
2. **作为 Claude Code plugin**：v1 没做（需要把 `.claude/agents/` 和 `.claude/commands/` 重组到 `skill/` 目录、写 SKILL.md 描述）。如果有需要，参考设计文档 §9.3 的 "后续可能扩展"。

---

## 已知限制 / 后续工作

v1 故意保持精简，以下是已知的取舍：

- **不支持 arXiv URL 直接抓取**：用户需要自己把 PDF 下载到本地。后续可加 arXiv 源拉取（拿 LaTeX 源比 PDF 解析更准）。
- **不支持跨论文对比 / 知识图谱**：v1 单篇精读为先。
- **`section_mismatch` 校验未实现**：spec §4.8 列了三种 verify_final 失败类型，目前只实现了 `not_in_paper` 和 `not_in_judge`。Synthesizer 理论上可以把对的 quote 配错的 section 编号，目前不会被拦住。
- **`FOOTNOTE_RE` 只认直引号 `"..."`**：如果文本编辑器把直引号改成了中文弯引号 `"..."`，正则会漏掉。
- **Token budget 是软警告，不是硬限**：超长论文会发警告但 `--auto` 模式下会继续往下跑。
- **图表理解**：当前完全靠 Marker 把表格/figure 做成文字。没有 multi-modal 单独看图的能力。
- **Marker 1.x 兼容**：`_extract_page_text` 是 duck-typing，Marker 升级 major 版可能会回退到单 page 桶。

---

## 设计与决策

设计过程（含为什么选这套架构而不是别的）见 `docs/superpowers/specs/`。
具体到每个文件、每个测试的实施计划见 `docs/superpowers/plans/`。

简短回顾：

- **为什么双 reader 而不是单 reader**：靠交叉验证抓"两个都过了 verifier 但事实矛盾"的幻觉。
- **为什么强制 quote 锚点而不是 page reference**：page 太粗，`Grep` 验不动；quote 必须是原文 verbatim 才能 Python 自动校验。
- **为什么用 Claude Agent SDK / Claude Code 而不是裸 Anthropic SDK**：subagent 调度、tool use、文件 I/O、HITL 都是 Claude Code 内置；用裸 SDK 要自己写 orchestrator + permission 系统。
- **为什么 1M context 全文进而不是 RAG**：可靠性优先时 chunk 边界切碎语义、关键 caveat 漏召回是常见事故。Opus 4.7 1M context 可以塞 80K tokens（约 100 页）。

---

## License & Acknowledgments

个人项目，自用为主。

依赖项的 license 见各自仓库：
- [Marker](https://github.com/VikParuchuri/marker)（PDF 解析）
- [rapidfuzz](https://github.com/maxbachmann/RapidFuzz)（fuzzy match）
- [Pydantic](https://github.com/pydantic/pydantic)（schema）
- [PyMuPDF](https://pymupdf.readthedocs.io/)（PDF fallback）

整体设计 + 实施由 Claude Opus 4.7 协助完成。
