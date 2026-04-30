# help-me-read-papers — Design Spec

**Date**: 2026-04-29
**Status**: Draft, awaiting user review
**Author**: luborui (with Claude)

---

## 1. 目标 (Goal)

一个帮我深度精读单篇论文的 agent pipeline。**首要目标是可靠性 / 减少幻觉**：最终带读里出现的每个论断都必须能 trace 回原文位置（章节 + 页码 + 原文片段）。

非目标：

- 不追求覆盖速度（不是批量摘要器）
- 不追求一次写出"绝对客观"的带读（synthesizer 可以表达观点，但需明确区分作者声明 vs. 我评）
- 不做跨论文对比 / 知识图谱（单篇精读为先）

## 2. 核心决策快照

| 维度 | 决定 |
|---|---|
| 主要目标 | **可靠性优先 / 减少幻觉** |
| Pipeline 形态 | planner → 双 reader（交叉验证） → verifier → judge → synthesizer |
| 输入 | **PDF**（中等论文为主，少量长篇 30–100 页） |
| 上下文策略 | **全文进 context**（依赖 1M context），prompt cache 压成本 |
| PDF 解析 | **结构化解析器**（Marker 或 MinerU，二选一在 plan 阶段定） |
| Reader 输出契约 | 每条 claim 必须带 `{section, page, quote}` 锚点 |
| Verifier 三检 | 锚点存在性 / 语义一致性 / 作者声明 vs 引用他人 |
| Verifier 失败处置 | **revise 一轮**，仍不过则 drop |
| Cross-validation | **三种信号全要**：重复=high confidence、冲突=forced re-read、独有=medium confidence |
| 最终输出 | **叙事型带读文章**（公众号 / 博客风），每论断带脚注式锚点 |
| HITL pause 点 | 默认 pause 1 + qa；`--auto` / `--mode` / `--pause` / `--no-qa` 切换 |
| 中间产物存档 | 全部存盘到 `runs/<slug>-<ts>/` |
| Tech stack | **Claude Agent SDK**（实际复用 Claude Code runtime） |
| Entry point | **Claude Code skill / slash command**: `/read-paper <file.pdf>` |

## 3. 架构

```
┌─────────────────────────────────────────────────────────┐
│  Claude Code (host runtime)                              │
│  ┌─────────────────────────────────────────────────┐    │
│  │  /read-paper <file.pdf>  (slash command)        │    │
│  │     ↓                                           │    │
│  │  SKILL.md  ──── 主控 agent (Claude Code 自身)   │    │
│  │     ↓ Task dispatch                             │    │
│  │  ┌──────────┬──────────┬──────────┬──────────┐  │    │
│  │  │ planner  │ reader×2 │ judge    │ synth.   │  │    │
│  │  │          │ verifier │          │          │  │    │
│  │  │ subagent │ subagent │ subagent │ subagent │  │    │
│  │  └──────────┴──────────┴──────────┴──────────┘  │    │
│  └─────────────────────────────────────────────────┘    │
│                       ↑↓                                 │
│  ┌─────────────────────────────────────────────────┐    │
│  │  确定性 Python 工具 (run via Bash)              │    │
│  │  - parse_pdf.py        Marker / MinerU          │    │
│  │  - verify_anchors.py   string match + fuzzy     │    │
│  │  - verify_final.py     synthesizer 防幻觉       │    │
│  │  - archive_run.py      manifest + index         │    │
│  └─────────────────────────────────────────────────┘    │
│                       ↑↓                                 │
│  ┌─────────────────────────────────────────────────┐    │
│  │  Workspace 文件系统                             │    │
│  │  runs/<paper-slug>-<timestamp>/                 │    │
│  │    ├── source.pdf                               │    │
│  │    ├── parsed/  (Marker 输出)                   │    │
│  │    ├── plan.json                                │    │
│  │    ├── reader_a/  reader_b/                     │    │
│  │    ├── judge.json                               │    │
│  │    └── final.md                                 │    │
│  └─────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────┘
```

### 关键设计选择

- **Subagent ≠ Python 函数**：planner / reader / verifier / judge / synthesizer 都是 Claude Code `.claude/agents/*.md`，主控通过 Task tool 派发
- **确定性工作不让 LLM 干**：PDF 解析、claim 锚点 string match、文件归档都用 Python 脚本，由主控用 Bash tool 触发——更便宜、更可靠、更可测
- **状态全部走文件系统**：每个 stage 读上一个 stage 的产物，写自己的产物。无内存状态，意味着任何 stage 失败可以单独重跑

## 4. 组件契约

### 4.1 `planner` subagent

- **输入**: `parsed/paper.md` + `parsed/structure.json`
- **输出**: `plan.json`
  ```ts
  {
    paper_meta: { title, authors, venue, year },
    tldr: string,
    directions: [{
      id: string,                 // "D1", "D2"...
      title: string,
      rationale: string,
      anchors_hint: string[]      // 涉及的章节号
    }],
    key_questions: [{
      id: string,                 // "Q1"...
      question: string,
      direction_id: string,
    }],
    must_ground: string[]         // 哪些 claim 必须严格 grounded
  }
  ```
- **工具**: `Read`
- **Prompt 要点**: 只做计划不下结论；directions 控制在 3-5 个；key_questions 控制在 5-10 个；不允许写"作者认为 X"

### 4.2 `reader` subagent（实例化两次：reader_a, reader_b）

- **输入**: `parsed/paper.md` + `plan.json`
- **输出**: `reader_<a|b>/claims.json`
  ```ts
  {
    by_direction: {
      [direction_id]: [{
        claim: string,
        anchor: {
          section: string,        // "4.2"
          page: number,
          quote: string,          // 原文 verbatim
        },
        type: "fact" | "method" | "result" | "limitation",
        author_voice: boolean,    // true=作者结论；false=引用/背景
      }]
    },
    by_question: {
      [question_id]: { answer: string, supporting_claim_ids: string[] }
    }
  }
  ```
- **工具**: `Read`, `Grep`
- **Prompt 要点**: 不带锚点的 claim 一律不许写；quote 必须 verbatim（允许 `...` 省略首尾不动）；明确区分作者声明 vs 引用他人；同一 direction 下 5-15 条 claim

### 4.3 Verifier（混合：Python + subagent）

#### 4.3.1 `verify_anchors.py`（Python，每次 reader 输出后立刻跑）

- **输入**: `reader_<x>/claims.json` + `parsed/paper.md`
- **逻辑**: 对每个 claim 的 `anchor.quote`，用 `rapidfuzz` 在 paper 里搜，阈值 ≥ 90
- **输出**: `reader_<x>/claims_anchored.json`，每条 claim 多 `anchor_exists: bool` + `match_offset` / `best_candidate`

#### 4.3.2 `verifier` subagent（LLM）

- **输入**: `reader_<x>/claims_anchored.json` + `parsed/paper.md`
- **任务**: 对 anchor_exists=true 的 claim，做语义一致性 + author/cited 判断
- **输出**: `reader_<x>/verdict.json`
  ```ts
  {
    [claim_id]: {
      verdict: "pass" | "overgeneralization" | "wrong_voice" | "anchor_missing",
      explanation: string,
    }
  }
  ```
- **工具**: `Read`

#### 4.3.3 Revise loop（主控编排）

- 任何 verdict ≠ "pass" 的 claim → 主控喂回原 reader subagent revise，最多 1 轮
- revise 后再过一次 `verify_anchors` + `verifier`
- 仍不过 → drop 到 `reader_<x>/dropped.json`

### 4.4 `judge` subagent

- **输入**: `reader_a/claims_final.json`, `reader_b/claims_final.json`, `parsed/paper.md`
- **任务**:
  1. 按 direction + 语义相似度匹配 a/b 的 claim
  2. 分类：agreed (high) / conflicts / unique (medium)
  3. 冲突仲裁：对 conflict claim 自己回原文核（最多 1 次）
- **输出**: `judge.json`
  ```ts
  {
    agreed: [{ claim, anchor, confidence: "high", source: ["a","b"] }],
    unique: [{ claim, anchor, confidence: "medium", source: ["a"|"b"] }],
    conflicts_resolved: [{ winner_claim, loser_claim, judge_reasoning }],
    conflicts_unresolved: [{ a_claim, b_claim, note }],
    coverage_report: {
      covered_directions: string[],
      uncovered_directions: string[],
      covered_questions: string[],
      uncovered_questions: string[],
    }
  }
  ```
- **工具**: `Read`

### 4.5 `synthesizer` subagent

- **输入**: `judge.json` + `plan.json` + `parsed/paper.md`
- **任务**: 写叙事型带读，每个论断带脚注式锚点
- **输出**: `final.md`
  ```markdown
  # <Paper Title> 带读

  > TL;DR + 一段总评

  ## 一、问题与背景
  ## 二、核心方法
  ## 三、实验与结果
  ## 四、值得 push 的点 / 局限

  ---
  ## 锚点索引
  [^1]: §4.2, p.7, "we observe a 30% reduction..."
  ```
- **Prompt 要点**:
  - 只能用 `judge.json` 里的 claim，不许新增
  - high-confidence claim 优先用，medium 的语气放弱（"作者似乎暗示..."）
  - 不能 reference `conflicts_unresolved`（除非显式说"这点存在不确定性"）
  - 风格走"陪读"基调

### 4.6 Q&A 模式（可选 pause 3）

- final.md 出来后，主控保留 workspace 上下文进入 REPL
- 用户每个问题，主控用 `Read` 直接查 plan / claims_final / paper / final.md
- 不再 spawn subagent，主控自己回答
- 退出条件：用户输入 `/exit` 或 `--no-qa` 启动

### 4.7 确定性 Python 工具

| 脚本 | 触发时机 | 职责 |
|---|---|---|
| `parse_pdf.py` | pipeline 入口 | PDF → markdown + structure.json |
| `verify_anchors.py` | 每次 reader 输出 claims 后 | string match 检查 anchor 存在性 |
| `verify_final.py` | synthesizer 之后 | 抽 final.md 脚注 quote 回扫，防 synth 幻觉 |
| `archive_run.py` | pipeline 结束 | 生成 manifest.json + 更新 runs/index.md |

所有都通过 Bash tool 触发。

### 4.8 `verify_final.py` 详细算法

第 5 道防线，关键路径，单独展开：

- **输入**: `final.md` + `judge.json` + `parsed/paper.md`
- **算法**:
  1. 用正则解析 `final.md` 末尾"锚点索引"块，提取所有脚注：`[^N]: §<section>, p.<page>, "<quote>"`
  2. 对每个脚注 `(section, page, quote)`：
     - **(a) 原文存在性**: 用 `rapidfuzz` 在 `parsed/paper.md` 搜 quote，阈值 ≥ 90
     - **(b) judge 关联性**: 在 `judge.json.agreed ∪ unique ∪ conflicts_resolved.winner` 里找 anchor.quote 与本脚注 quote 同样 fuzzy match 的 claim
  3. 任一失败 → 该脚注列入 `failed_anchors`
  4. 主控读 `failed_anchors`：
     - 全 pass → 进 archive
     - 有 fail → 把 `failed_anchors` 列表反馈给 synthesizer 重写 `final.md`（最多 1 次）
     - 重写后仍 fail → 中止 pipeline，把 `final.md` 标 `final.UNVERIFIED.md`，要求用户人工 review
- **输出**: `verify_final_report.json`
  ```ts
  {
    total_anchors: number,
    passed: number,
    failed_anchors: [{
      footnote_id: string,
      quote: string,
      reason: "not_in_paper" | "not_in_judge" | "section_mismatch",
    }]
  }
  ```

## 5. Data Flow & HITL 控制流

### 5.1 时序（默认 standard 模式：pause 1 + qa）

```
用户:  /read-paper foo.pdf
  │
  ▼
[主控]
  │ 1. 创建 runs/<slug>-<ts>/ workspace
  │ 2. Bash: parse_pdf.py foo.pdf → parsed/
  │
  ▼
[planner subagent]  (Task dispatch)
  │ Write plan.json
  ▼
┌─────────────────────────────────────────┐
│ ⏸ PAUSE 1 (默认开启)                    │
│ 主控打印 plan.json 给用户              │
│ 用户用自然语言编辑（"删 D2，加方向 X"）│
│ 主控更新 plan.json，保留 plan.original │
│ --auto 模式直接跳过                     │
└─────────────────────────────────────────┘
  │
  ▼
[reader_a]   ┃   [reader_b]    (Task tool 并行)
  │          ┃          │
  ▼          ▼          ▼
[Bash: verify_anchors.py × 2]   (并行)
  ▼
[verifier_a]  ┃  [verifier_b]   (并行)
  ▼
[主控: revise loop, 最多 1 轮]
  │ 输出: reader_<x>/claims_final.json
  ▼
[judge subagent]
  │ Write judge.json
  ▼
[主控: 覆盖度检查]
  │ if uncovered_directions ≠ []:
  │   ⚠ 报警：N 个方向没人讲清，请用户决定
  │   选项：[ignore] / [edit final 时手动补] / [trigger 针对性 reader]
  ▼
┌─────────────────────────────────────────┐
│ ⏸ PAUSE 2 (默认关闭, --pause claims)    │
│ 主控打印 judge.json 摘要               │
│ 用户标"重点强调 X" / "弱化 Y"          │
└─────────────────────────────────────────┘
  │
  ▼
[synthesizer subagent]
  │ Write final.md
  ▼
[Bash: verify_final.py]
  │ 抽 final.md 脚注 → 回扫 paper + judge
  │ 失败 → 反馈给 synthesizer 重写一次
  ▼
[Bash: archive_run.py]
  │ 生成 manifest.json + 更新 runs/index.md
  ▼
┌─────────────────────────────────────────┐
│ ⏸ PAUSE 3 / Q&A 模式 (默认开启)         │
│ 主控保留 workspace context              │
│ /exit 或 --no-qa 跳过                   │
└─────────────────────────────────────────┘
```

### 5.2 文件系统快照

```
runs/
├── index.md
└── attention-is-all-you-need-20260429-1530/
    ├── manifest.json
    ├── source.pdf
    ├── parsed/
    │   ├── paper.md
    │   └── structure.json
    ├── plan.json
    ├── plan.original.json
    ├── reader_a/
    │   ├── claims.json
    │   ├── claims_anchored.json
    │   ├── verdict.json
    │   ├── claims_revised.json
    │   ├── claims_final.json
    │   └── dropped.json
    ├── reader_b/                  # 同 reader_a
    ├── judge.json
    ├── final.md
    └── qa_session.md
```

### 5.3 模式开关

| 模式 | Pause 1 | Pause 2 | Pause 3 (QA) | 用途 |
|---|---|---|---|---|
| `standard`（默认） | ✅ | ❌ | ✅ | 单篇精读 |
| `--auto` | ❌ | ❌ | ❌ | 批处理 |
| `--pause claims` | ✅ | ✅ | ✅ | 高度可控 |
| `--no-qa` | ✅ | ❌ | ❌ | CI / 跑完即走 |
| `--mode heavy` | ✅ | ✅ | ✅ | 全套 HITL |

### 5.4 Pause 1 的交互方式

用户用自然语言编辑 plan，**不走 `$EDITOR`**。例如用户对话里说："把 D2 删掉，加一个 D6: 'attention 头数对长序列建模的影响'"，主控读懂后更新 `plan.json`，原版保留为 `plan.original.json`。这与 Claude Code 的交互习惯一致。

### 5.5 Uncovered direction 处置

判完发现 `coverage_report.uncovered_directions` 非空时，**报警让用户拍板**，不自动 trigger 二次 reader（避免循环 + token 失控）。用户可选：

- `ignore`：直接进 synthesizer
- 在 pause 2 / final.md 阶段手动补
- 显式让主控对那个 direction 起一个新 reader（用户主动触发）

## 6. 错误处理

| 失败 | 严重程度 | 处置 |
|---|---|---|
| Marker 解析失败 | High | Fallback 到 PyMuPDF；警告"锚点精度下降"，让用户决定继续 or 中止 |
| Marker 输出明显残缺（0 页 / 0 章节） | High | 中止，要求改用其他 PDF 源 |
| Planner 输出 schema 不合法 | Medium | retry 1 次；仍失败 → 中止 |
| Planner 写了 claim 而非 plan | Medium | schema 校验 reject，同上 retry |
| Reader claim 缺 anchor / quote 空 | Low | 该条直接 reject，记 dropped.json |
| Reader 大批量产出无效 claim（>50%） | High | 中止，提示"reader 在编"，让用户检查 plan / paper |
| Verify revise 后仍不过 | Low | drop 到 dropped.json，pipeline 继续 |
| Judge 匹配率为 0 | Medium | 警告但继续，所有 claim 走 unique；最终带读会偏弱 |
| **Synthesizer 引入 judge.json 没有的 claim** | **Critical** | `verify_final.py` 拦截，反馈给 synth 重写一次 |
| Pipeline 中途中断 | Low | `--resume <run-id>` 从最近成功的 stage 继续 |
| Token 预算异常 | Medium | 入口预估 token，超阈值（如 200K input total）警告并 confirm |

### 6.1 防幻觉五道防线

```
1. Reader 自报锚点          (reader 输出 schema 强制带 quote)
        ↓
2. Python 锚点存在性校验   (verify_anchors.py, fuzzy match)
        ↓
3. LLM 语义一致性 + voice 校验  (verifier subagent)
        ↓
4. 交叉验证                (judge: agreed/conflicts/unique)
        ↓
5. Synthesizer 输出回扫    (verify_final.py 抽脚注 → match)
```

只要这条链不绕过，最终带读里出现的每个论断都能 trace 到原文位置。

## 7. Testing

### 7.1 Python 确定性部分（pytest）

| 测什么 | 怎么测 |
|---|---|
| `parse_pdf.py` | fixture: 1 篇 arXiv paper + 1 篇带复杂表格的 PDF |
| `verify_anchors.py` | fixture pairs 覆盖 exact / fuzzy / no-match / 跨段 / 数学符号 |
| `verify_final.py` | fixture: 一份 final.md + judge.json，pass / reject 两个版本 |
| `archive_run.py` | 临时目录 + 假 stage 产物，断言 manifest 字段齐全 |

### 7.2 Subagent 验证（轻量 eval）

- `tests/fixtures/papers/` 放 3-5 篇代表性 paper
- 每个 stage 配 1-2 个 "golden" 期望产物（结构完整 + 关键 claim 命中）
- E2E smoke：`--auto` 跑一篇 fixture，断言：
  - `final.md` 存在且非空
  - `verify_final.py` 通过
  - `dropped.json` 比例 < 50%
  - 所有 stage 的 schema valid

### 7.3 不测的部分

- 不为每个 subagent 写大量 prompt eval（成本高，价值低）
- 不为最终带读做"质量评分"（主观）
- 不做 fuzz testing

## 8. 项目结构

```
help_me_read_papers/
├── .claude/
│   ├── agents/
│   │   ├── planner.md
│   │   ├── reader.md
│   │   ├── verifier.md
│   │   ├── judge.md
│   │   └── synthesizer.md
│   ├── commands/
│   │   └── read-paper.md             # /read-paper slash command
│   └── settings.json                 # 工具权限
# skill/SKILL.md 不在 v1 范围（v1 直接用 .claude/commands/ 即可）
# 后续若要做成可分发 plugin，再补 skill/ 目录
├── tools/
│   ├── parse_pdf.py
│   ├── verify_anchors.py
│   ├── verify_final.py
│   └── archive_run.py
├── tests/
│   ├── fixtures/
│   │   ├── papers/
│   │   └── golden/
│   ├── test_parse_pdf.py
│   ├── test_verify_anchors.py
│   ├── test_verify_final.py
│   └── test_e2e_smoke.py
├── runs/                             # gitignore
│   ├── index.md
│   └── <slug>-<ts>/...
├── pyproject.toml
├── README.md
└── docs/superpowers/specs/2026-04-29-help-me-read-papers-design.md
```

## 9. 范围与未来工作

### 9.1 本期范围

- 单篇 PDF 输入
- Marker 或 MinerU 一选一（plan 阶段定）
- 5 个 subagent + 4 个 Python 工具
- 默认 standard 模式
- E2E smoke + 关键 Python 单测

### 9.2 明确不做

- 跨论文对比
- 知识图谱 / 引用图
- arXiv 自动抓取（用户自己下 PDF）
- 多语言（中文 paper 待后续）
- Web UI（CLI / Claude Code 内置 REPL 即可）

### 9.3 后续可能扩展

- 加 arXiv URL 输入（拉源 LaTeX，锚点更精确）
- 加图表理解（关键 figure 单独 multi-modal 调用）
- Q&A 阶段的对话沉淀回 final.md
- 多篇 paper 的 cross-reference

## 10. Open Questions（实施时再定）

- Marker vs MinerU 二选一（plan 阶段对 fixture 跑一次质量对比）
- Token 预算阈值具体数值（先 200K input warning，跑过几篇调）
- Fuzzy match 阈值（rapidfuzz score ≥ 90 是 ballpark，跑过 fixture 后调）
- `runs/` 放仓库内并 gitignore（v1 决定）。日后若多机共享，再考虑 `~/.help-me-read-papers/runs/`
