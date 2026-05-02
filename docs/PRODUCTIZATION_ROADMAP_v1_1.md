# Supply Chain AI Control Tower Productization Roadmap v1.1

> **核心变化**:以后不是"看 Roadmap 做工程",而是:
>
> **RFC 是 Spec / Source of Truth;Roadmap 是 Execution Plan。**
> 字段、API、边界、不变量以 RFC 为准;工程顺序、PR 粒度、Claude Code prompt 模板以 Roadmap 为准。
>
> 这个层级必须写进 M0 文档里,否则 Claude Code 后面很容易只读 Roadmap,漏掉 RFC 里的 truth 类型、prompt versioning、evidence export、测试不变量等关键内容。RFC 已经明确 B5 不能变成 live operations platform,产品化要新增 Path P、Operations API 和 Operator Console;同时 B5 仍是 read-only Evidence Console。现有 B5 handoff 也明确 B5 是 GET-only、artifact-driven、canonical viewer,不执行 runtime、不跑 agents、不写入、不 recompute。

---

## 0. Roadmap v1.1 的新增原则

### 0.1 文档优先级

| 文档 | 角色 | 冲突时如何处理 |
|---|---|---|
| **RFC / PRODUCT_SPEC** | 产品规范层 | 字段、API、边界、不变量、truth semantics 以 RFC 为准 |
| **Roadmap** | 工程执行层 | milestone 顺序、slice 大小、prompt 模板、测试加入节奏以 Roadmap 为准 |
| **Boundary / Ownership docs** | Claude Code 执行护栏 | 每轮 coding prompt 必须引用 |
| **ADRs** | 架构决策记录 | 记录为什么这么选,防止后续反复摇摆 |

> **补充规则**:ADRs 可以解决 RFC §25 的 open questions(RFC 显式声明的待决项)。ADRs 不得与 RFC 的已锁定决策冲突。如果某个 ADR 必然与 RFC 冲突,必须在同一 PR 中以显式文档变更修订 RFC。

### 0.2 已采纳 Claude 建议

| 建议 | 是否采纳 | 如何落地 |
|---|---|---|
| RFC 是 spec,Roadmap 是 execution plan | 采纳 | M0.2 写入 Productization Boundary |
| 加 Code Reconnaissance Slice | 采纳 | 新增 M0.0 |
| 每个 schema PR 对照 RFC 字段 | 采纳 | M0.4 + M3.1 要求 RFC field mapping |
| 明确 append event endpoint 语义 | 采纳 | 新增 ADR-004 |
| 显式回答 RFC 7 个 open questions | 采纳 | M0.5 ADRs |
| Prompt Versioning 缺失 | 采纳 | 新增 M3.9 |
| Audit append-only DB 层保护 | 采纳但分阶段 | M2.10 做 DB trigger;M7 hardening 可做 DB role/grant |
| M7.5 B5 compatibility 判定条件不清 | 采纳 | M7.1 写明目标是 B5 1.0 superset,不触发 MAJOR bump |
| Prompt 模板单独成文档 | 采纳 | 新增 CLAUDE_CODE_PROMPT_TEMPLATE.md |

---

## 1. RFC Open Questions 的正式决策

这些应写入 `docs/product/ADR/`。

| RFC 问题 | 决策 | 理由 |
|---|---|---|
| **Q1** `backend_ops/` 在当前 repo 还是新 repo copy? | 在你复制出的 `supply-chain-ai-control-tower` 文件夹内工作。后续完成后可推为新的 GitHub project。 | 你已经从 `supply-chain-twin-D3_pathc` 复制出新 workspace。这样不会污染课程最终基线,也能保留完整历史结构。 |
| **Q2** `frontend_ops/` 新 app 还是整合进现有 Next.js? | 新建独立 `frontend_ops/` app。 | 现有 `frontend/` 是 B5 Evidence Console,不能混入 write UI。 |
| **Q3** SQLAlchemy 还是 SQLModel? | 推荐 **SQLAlchemy 2.0 + Alembic + 独立 Pydantic schemas**,不用 SQLModel 作为主 DB 层。 | SQLModel 更适合快速 CRUD、减少重复;但本项目更重视 DB model / API schema / audit invariant 的显式分离。SQLAlchemy 2.0 已支持 typed declarative mapping,Alembic 迁移也更标准。RFC 也把 SQLAlchemy 2.0 或 SQLModel 都列为可选,但强调 Alembic、PostgreSQL、schema discipline。 |
| **Q4** migrations 第一片就做吗? | **是,M1 就做 Alembic。** | Postgres 是 operations source of record,不能先用临时表/手写 `create_all` 糊过去。 |
| **Q5** demo auth 怎么做? | v0.1 做 **seeded users + frontend user switcher + backend `X-Demo-User-Email` header**,不做密码/session/OAuth。 | RFC 明确 Full OAuth/SSO 是 v0.1 non-goal,同时建议 seeded users。但 `HumanSignedDecision` 需要 user_id/role,所以必须有"演示身份",而不是完全无身份。 |
| **Q6** 第一版 recommendation 用旧 Path B/C 还是新写? | **新写 product recommendation kernel,rules-first**;旧 Path B/C 只读参考。 | Path B/C 是 research/evidence runtime,不应该第一阶段接入生产写路径。先做 product-grade deterministic kernel,后续再评估是否抽 shared decision kernel。 |
| **Q7** 第一个 demo incident type? | **主线用 stockout;次选 carrier delay。** | Stockout 更适合电商/履约 ops manager:库存不足、SLA 风险、补货/转仓/补偿动作都容易讲清楚。carrier delay 作为第二个样例保留。注意:这与 RFC §16.3 demo script(carrier delay)不一致,M8.4 demo script 将围绕 stockout 重写,carrier delay 在 M6 之后作为第二 incident type 引入。 |

---

## 2. 更新后的总体目录策略

### 短期目录

```text
supply-chain-ai-control-tower/
  backend/                  # existing B5 Evidence BFF, GET-only,
                            #   do not mutate into write API
  frontend/                 # existing B5 Evidence Console, read-only
  backend_ops/              # new write-enabled Operations API
  frontend_ops/             # new Operator Console
  shared/                   # minimal shared constants / schema literals only
  docs/product/             # RFC, roadmap, boundary, ADRs, runbooks
  demo_data/                # product demo seed data, not research oracle data
```

### 关键边界

```text
Do not write:
  data/cases/
  evaluation.py
  action_code_mapper.py

Do not add write routes:
  backend/
  frontend/

Do not mutate research runtime in early product slices:
  src/event_loop_c.py
  src/session/*
  scripts/session_eval_harness.py
  tools/bundler/*
```

Path C boundary 本身已经明确 research core 不得被 Path C runtime 触碰或导入,并且 `data/cases/*.json`、`evaluation.py`、`action_code_mapper.py` 属于冻结研究核心。

---

## 3. Milestone 0 — Architecture Freeze + Code Reconnaissance

### M0 目标

在任何产品代码之前,先让 Claude Code 明确真实 repo 结构、文件所有权、RFC 优先级、open questions 决策、prompt 模板和验收标准。

### M0 coding/documentation slices

| Slice | 做什么 | 目的 | 标准/要求 | 限制 | 风险 | 交付 |
|---|---|---|---|---|---|---|
| **M0.0 Code Reconnaissance** | 读取真实 repo 结构,重点看 `backend/`、`backend/tests/test_route_scan_get_only.py`、`tests/`、`pyproject.toml`/requirements、`docker-compose.yml`、`frontend/README.md` | 让后续文档基于真实代码,而不是假设 | 输出 `docs/product/CODE_RECON_REPORT.md` | 只读,不改代码 | 文件地图写错会导致后面 Claude 越界 | code recon report |
| **M0.1 Workspace Baseline** | 在 `supply-chain-ai-control-tower` 内建立新的 git baseline commit / tag | 保留复制后起点 | tag 如 `productization-baseline-from-b5` | 不改功能代码 | 无 baseline 难回滚 | git tag + note |
| **M0.2 Productization Boundary** | 新增 `PRODUCTIZATION_BOUNDARY.md` | 写清 RFC > Roadmap 优先级 | 明确 B5 read-only、Ops API write-enabled、L1 no-write、Postgres vs bundle | 不复述全文 RFC | 规则太泛 | boundary doc |
| **M0.3 File Ownership Map** | 新增 `FILE_OWNERSHIP_MAP.md` | 告诉 Claude 哪些能改/只读/禁止 | allowed / read-only / forbidden 三类 | 不留模糊空间 | 漏掉关键文件 | ownership map |
| **M0.4 Acceptance Matrix** | 新增 `PRODUCT_ACCEPTANCE_MATRIX.md` | 每个 milestone 有验收口径 | 加入"五类 Truth 对照"和 RFC field mapping 要求 | 不写空泛 checklists | 后续 schema 偏离 RFC | acceptance matrix |
| **M0.5 ADRs for Open Questions** | 写 ADR-001 到 ADR-007 | 正式回答 RFC 7 个 open questions | 包含 SQLAlchemy、demo auth、rules-first recommendation、stockout-first | 不再反复讨论 | ADR 写得含糊 | ADR docs |
| **M0.6 Claude Prompt Template** | 新增 `CLAUDE_CODE_PROMPT_TEMPLATE.md` | 每轮 coding prompt 固定格式 | read first / allowed / forbidden / task / acceptance / stop condition | 不写成聊天风格 | Claude 不按边界做 | prompt template |

### M0 新增 ADR 建议

```text
ADR-001 Workspace Strategy: copied workspace `supply-chain-ai-control-tower`
ADR-002 Operator Console App Strategy: separate `frontend_ops/`
ADR-003 Database Layer Strategy: SQLAlchemy 2.0 + Alembic + Pydantic schemas
ADR-004 Event Append Strategy: incidents have append-only event history
ADR-005 Demo Identity Strategy: seeded users + X-Demo-User-Email
ADR-006 Recommendation Strategy: new product rules kernel first
ADR-007 Demo Incident Strategy: stockout first, carrier delay second
```

---

## 4. Milestone 1 — Local Infrastructure

### M1 目标

建立独立 Operations API + Postgres + Alembic + seed data,不碰 B5。

RFC 推荐第一工程 slice 就是新建 Operations API skeleton,并带 Postgres-backed Incident、Event、AuditLog、HumanDecision 表,且不触碰 B5;验收包括 B5 tests 仍通过、Ops API 独立运行、每个 write append audit、不写 `data/cases`、Docker Compose 启动 Postgres + Ops API。

### M1 coding slices

| Slice | 做什么 | 目的 | 标准/要求 | 限制 | 风险 | 交付 |
|---|---|---|---|---|---|---|
| **M1.1 backend_ops/ skeleton** | 新建 FastAPI app、`GET /ops/health` | 建立独立产品 backend | app 独立启动;不 import B5 backend | 不改 `backend/` | 写路径混进 B5 | backend_ops + routers |
| **M1.2 Dependency setup** | 加 FastAPI/Pydantic v2/SQLAlchemy/Alembic/psycopg/pytest | 建 DB/API 基础 | 依赖最小化 | 不升级无关前端依赖 | 依赖冲突 | requirements update |
| **M1.3 DB settings** | 配置 Postgres URL/env | 本地可连接 DB | `.env.example`;settings class | 不硬编码密码 | 本地配置混乱 | config module |
| **M1.4 Alembic scaffold** | 初始化 migrations | DB schema 可版本化 | `alembic upgrade head` 成功 | 不用 `create_all` 代替 migration | 后续迁移难维护 | alembic dir |
| **M1.5 Identity tables** | `organizations`、`users`、`roles` | 支撑 signed human decision | seed `ops_manager@example.com`、`approver@example.com`、`admin@example.com` | 不做 OAuth | 过早 auth 复杂化 | models + migration |
| **M1.6 Initial ops tables** | `incidents`、`events`、`audit_logs`、`human_decisions` | 第一写路径骨架 | 字段对照 RFC minimal field | 不建 recommendation/action/outcome | schema 过重 | models + migration |
| **M1.7 Seed script** | seed org/users/sample stockout incidents | demo 可启动即看数据 | 5-10 sample incidents,其中 1 个 full walkthrough seed | 不读 `data/cases` | seed 污染 research data | scripts |
| **M1.8 Docker Compose** | 加 `postgres` + `operations_api` | 本地一键启动 | 不破坏 `evidence_bff`/`evidence_console` | 不加 Redis/worker/OTel | compose 冲突 | compose update |
| **M1.9 Infra tests** | health/migration/seed/no B5 mutation | 基础防线 | B5 GET-only test 仍通过 | 不写业务逻辑 | 测试太浅 | pytest tests |

---

## 5. Milestone 2 — Incident Store + Audit Backbone

### M2 目标

打通 incident/event/human decision/audit 的最小 operations record system。

### M2 coding slices

| Slice | 做什么 | 目的 | 标准/要求 | 限制 |
|---|---|---|---|---|
| **M2.1 Repository/service layer** | 建 repositories + services | 避免 route 里堆业务 | write 统一走 service | 不做过度抽象 |
| **M2.2 Create incident** | `POST /ops/incidents` | 产品事件入口 | 创建 incident + optional initial event + audit | 不跑 recommendation |
| **M2.3 List incidents** | `GET /ops/incidents` | 支撑 queue | status/severity/type filters | 不做复杂 search |
| **M2.4 Incident detail** | `GET /ops/incidents/{id}` | 支撑 detail workspace | incident + events + latest recommendation summary placeholder | 不返回巨量 audit |
| **M2.5 Append event** | `POST /ops/incidents/{id}/events` | 支撑事件历史和后续 mock webhook | append-only event history;写 audit | 不把 event 变 oracle truth |
| **M2.6 Status transition** | service-level transition | 管理 incident 生命周期 | OPEN / WAITING_HUMAN / ACTION_SUBMITTED / RESOLVED / CLOSED | 不允许任意字符串 |
| **M2.7 Human decision** | `POST /ops/incidents/{id}/human-decision` | 存 HumanSignedDecision | APPROVE/REJECT/OVERRIDE/REQUEST_MORE_INFO;rationale;signed_at;user role | 不执行 action |
| **M2.8 Audit timeline** | `GET /ops/incidents/{id}/audit` | 展示审计链 | 按时间排序;append-only | 不提供 update/delete API |
| **M2.9 Product invariant tests** | human decision writes audit、no L1 write、B5 GET-only | 防止边界漂移 | 覆盖 RFC invariant | 不只测 happy path |
| **M2.10 Audit append-only DB hardening v1** | DB trigger 阻止 `audit_logs` UPDATE/DELETE | DB 层防篡改 | UPDATE/DELETE `audit_logs` 抛错 | 不先做复杂 grants |

> **备注**:DB role/grant 可以放到 M7 hardening,不建议 M2 就做得太企业级。M2 先用 trigger 防 update/delete 更直接。

---

## 6. Milestone 3 — Recommendation Run

### M3 目标

为 incident 生成 rules-first governed recommendation,保存 GovernanceTruth、PolicyDecision、evidence、prompt/model metadata。第一版不接 Path B/C runtime。

RFC 对 v0.1 runtime mode 的要求是:默认 deterministic rules,LLM provider optional,fallback rules mode,并且 LLM call 要记录 model、prompt version、token estimate、latency。RFC 还要求 prompt 像 product code 一样管理,最小字段包括 `prompt_id`、`prompt_version`、`target_agent`、`created_at`、`change_note`、`regression_status`。

### M3 coding slices

| Slice | 做什么 | 目的 | 标准/要求 |
|---|---|---|---|
| **M3.1 Product truth schemas + RFC field map** | 定义 OracleTruth/GovernanceTruth/EffectiveDecision/HumanSignedDecision/ObservedOutcome 的产品解释和 schema mapping | 防止 Roadmap 漏掉 RFC §6 truth semantics | 每个 schema PR 附 RFC field mapping table |
| **M3.2 Recommendation tables** | `recommendations`、`policy_decisions` | 存推荐和 policy route | recommendation immutable;JSONB 存 governance/cost/ops/retrieval evidence |
| **M3.3 Stockout rules kernel** | 新写 stockout-first recommendation kernel | 第一 demo 高质量 | stockout → transfer / expedite / no action 等 bounded action |
| **M3.4 Policy gate** | AUTO_EXECUTE / HUMAN_REQUIRED | supervised routing | high severity/SLA/cost risk → HUMAN_REQUIRED |
| **M3.5 Run recommendation endpoint** | `POST /ops/incidents/{id}/run-recommendation` | 触发推荐 | 写 recommendation + policy_decision + audit |
| **M3.6 Evidence refs** | 保存规则证据和 context | UI 可解释 | 包含 stockout context、inventory gap、cost assumptions |
| **M3.7 Optional LLM provider seam** | 只加 interface,不依赖 key | 后续可插 LLM | rules default;LLM absent fallback |
| **M3.8 Recommendation immutability tests** | override/rerun 不改旧 GovernanceTruth | 保护审计 | old recommendation immutable |
| **M3.9 Prompt registry** | 新增 `prompt_versions` 表和 metadata | 满足 RFC prompt versioning | `prompt_id`/`version`/`target_agent`/`created_at`/`change_note`/`regression_status` |
| **M3.10 LLM call log placeholder** | 新增 `llm_call_logs` 可选表或 JSON field | 为未来 LLM 记录留位 | `model`、`prompt_version`、`token_estimate`、`latency_ms` |

### M3 完成标准

```text
POST /ops/incidents/{id}/run-recommendation
  => creates recommendation
  => creates policy_decision
  => appends audit
  => GovernanceTruth immutable
  => no human decision yet
```

---

## 7. Milestone 4 — Operator Console MVP

### M4 目标

新增 `frontend_ops/`,以 incident queue / decision workspace 为产品主入口。**不是 chatbot-first。**

RFC 明确产品 demo 应展示 live exception queue、governed recommendation、policy gate、人类签署决策、模拟执行、observed outcome、audit log、export bundle,且现有 B5 只能审阅 exported evidence,不能变 write surface。

### M4 coding slices

| Slice | 做什么 | 目的 | 标准/要求 | 限制 | 风险 | 交付 |
|---|---|---|---|---|---|---|
| **M4.1 frontend_ops/ scaffold** | 新建 Next.js/TS/Tailwind app | 独立 Operator Console | 不复用 B5 frontend 作为写界面 | 不改 `frontend/` | UI 混淆 | frontend_ops app |
| **M4.2 API client + Zod schemas** | 建 API client/types | 前后端 contract 清楚 | mirror backend response | 不直连 DB | schema drift | `lib/api.ts`, schemas |
| **M4.3 Demo user switcher** | ops_manager/approver/admin selector | 支撑 seeded demo auth | localStorage + `X-Demo-User-Email` header | 不做密码/login | 假 auth 被误解为生产 auth | user switcher |
| **M4.4 Incident Queue** | `/incidents` | 产品入口 | severity/status/SLA/recommended route/human-required | 不做 generic dashboard | 失去产品焦点 | queue page |
| **M4.5 Incident Detail** | `/incidents/[id]` | 决策上下文 | event context、stockout evidence、recommendation、policy decision | 不展示 B5 compare | 信息过载 | detail page |
| **M4.6 Decision Workspace** | approve/reject/override/request info | 人类签署 | reject/override 必填 rationale | 不执行 action | 空 rationale | form component |
| **M4.7 Audit Timeline UI** | 展示 audit | 审计可见 | event/recommendation/decision/status timeline | 不可编辑 audit | UI 与 DB 不一致 | timeline component |
| **M4.8 Recommendation trigger UI** | 按钮触发 recommendation | 操作闭环 | loading/error/success 状态 | 不偷偷自动跑 | 用户困惑 | trigger button |
| **M4.9 Frontend tests** | smoke tests | 防止基础页面坏 | queue/detail/decision render | 不做复杂 E2E | fragile tests | tests |
| **M4.10 Compose integration** | 加 `operator_console` | 本地一键体验 | ports/cors 正常 | 不破坏 B5 compose | local ports 冲突 | compose update |

### M4 完成标准

产品 demo 已经可以:
1. 打开 Operator Console;
2. 看到 incident queue;
3. 打开 incident detail;
4. 触发 recommendation;
5. 查看 policy route;
6. approve/reject/override;
7. 看到 audit timeline 更新。

---

## 8. Milestone 5 — Action + Outcome

### M5 目标

打通 human decision 后的 simulated action execution 和 ObservedOutcome,形成完整 product loop。

### M5 coding slices

| Slice | 做什么 | 目的 | 标准/要求 | 限制 | 风险 | 交付 |
|---|---|---|---|---|---|---|
| **M5.1 Action/outcome tables** | `action_attempts`、`observed_outcomes` | 执行闭环 | action_type/status/request/response/cost/sla/delay | 不接真实 API | schema 不够 | migration |
| **M5.2 Execution preconditions** | 定义 execute 条件 | 防止绕过审批 | HUMAN_REQUIRED 必须 APPROVE/OVERRIDE | LLM 不可执行 | policy bypass | service guard |
| **M5.3 Stockout execution simulator** | deterministic simulated execution | demo 可跑 | transfer stock / expedite replenishment / compensate / no action 有固定效果 | 不改旧 TwinState runtime | 太假 | simulator module |
| **M5.4 Execute endpoint** | `POST /ops/incidents/{id}/execute-action` | 写 ActionAttempt | 写 action_attempt + audit + status | 不直接变 oracle | 状态不一致 | endpoint |
| **M5.5 Record outcome** | `POST /ops/incidents/{id}/record-outcome` | 写 ObservedOutcome | outcome 不等于 OracleTruth;写 audit | 不写 `data/cases` | 污染 benchmark | endpoint + tests |
| **M5.6 Close incident** | 关闭 lifecycle | 完成流程 | RESOLVED/CLOSED 状态合理 | 不改历史 decision | 状态混乱 | status service |
| **M5.7 Action Monitor UI** | 展示 execution/outcome | 产品体验完整 | status/cost_actual/sla_preserved/delay | 不做复杂 analytics | UI 脱节 | UI component |
| **M5.8 Full audit chain test** | create → recommend → decide → execute → outcome | 验证闭环 | audit 包含所有关键事件 | 不测真实 UI | 漏审计 | integration test |

### M5 完成标准

一个 incident 可以完成:

```text
create incident
  run recommendation
  human approve/override
  execute simulated action
  record observed outcome
  close incident
  view full audit timeline
```

---

## 9. Milestone 6 — Configurable Twin

### M6 目标

从 seed-only demo 升级为 configurable supply-chain sandbox。先支持 stockout 场景,再加入 carrier delay。

### M6 coding slices

| Slice | 做什么 | 目的 | 标准/要求 | 限制 | 风险 | 交付 |
|---|---|---|---|---|---|---|
| **M6.1 Network tables** | `networks`/`suppliers`/`warehouses`/`carriers`/`customer_zones`/`inventory`/`SLA`/`cost_policies` | 支撑 twin sandbox | 有 `organization_id` | 不做完整 ERP | 过度建模 | migration |
| **M6.2 Network CRUD** | `/ops/networks` | 管理 demo network | create/list/detail/update | 不做 full tenant isolation | scope 膨胀 | endpoints |
| **M6.3 CSV import** | inventory/orders/events CSV | 快速导入 | validation + error report | 不接真实 ERP | CSV debug 难 | import service |
| **M6.4 JSON import** | full network JSON | deterministic demo | JSON schema | 不收任意 JSON | 输入失控 | endpoint |
| **M6.5 Mock webhook** | mock event ingestion | 模拟外部系统 | 创建/追加 event + audit | 不公网暴露 | 被误解为真实 connector | endpoint |
| **M6.6 Stockout incident generation** | 从 inventory/orders 生成 stockout incidents | 连接 twin 和 ops | gap、affected orders、SLA risk | 不生成 oracle truth | 逻辑不透明 | generation service |
| **M6.7 Recommendation uses twin context** | recommendation 读取 inventory/SLA/cost context | 推荐更真实 | evidence 包含库存缺口、候选仓、客户区、SLA policy | 不调用 L1 | context 不一致 | kernel update |
| **M6.8 Config UI** | network setup/import 页面 | 演示完整 | sample download/import result | 不抢主线 | UI 过重 | settings page |
| **M6.9 Demo dataset** | stockout-first demo data | 可复现 portfolio demo | 5-10 incidents + 1 full walkthrough | 不用 research cases | 数据不可信 | demo dataset |

> **备注**:M6.1 必须包含 `carriers` 表(RFC §10.2 列出且 M6.3 CSV import 引用了 `carriers.csv`)。

### M6 完成标准

- 用户可以创建/导入一个 network;
- 可以基于 network 生成 incidents;
- recommendation 使用 network context;
- demo 不依赖真实 ERP/WMS/TMS;
- 所有 import/write 都有 audit 或 import log。

---

## 10. Milestone 7 — Evidence Export to B5

### M7 目标

把 Operations DB 中的 completed incident 导出为 B5 可读 evidence bundle。**B5 仍然 read-only。**

B5 bundle contract 明确它是 B5 消费的 read-only contract,不引入 write-path API,也不改变 runtime artifact-producing files。RFC 也明确 Operations DB 是 live system of record,bundle 是 review package,并列出 product evidence export 内容。

### M7 coding slices

| Slice | 做什么 | 目的 | 标准/要求 | 限制 | 风险 | 交付 |
|---|---|---|---|---|---|---|
| **M7.1 Product Evidence Export Contract** | 写 `PRODUCT_EVIDENCE_EXPORT_CONTRACT.md` | 定义 DB → bundle | 目标是 B5 1.0 contract 的 **pure superset**;不触发 MAJOR bump | 不先改 B5 | export 与 B5 不兼容 | contract |
| **M7.2 Exporter package** | DB 生成 bundle dir | evidence package | deterministic JSON, sorted keys | 不 mutate showcase bundles | 覆盖旧 bundle | exporter |
| **M7.3 Single incident export endpoint** | `POST /ops/incidents/{id}/export-bundle` | 导出单 incident | 写 `evidence_exports` + audit | B5 不写回 | export 状态不同步 | endpoint |
| **M7.4 Review/audit report** | 生成 `review_report.md`、`audit_report.md` | 人可读证据 | template-based, fact-grounded | 不写 thesis-style claim | 叙事夸大 | renderer |
| **M7.5 B5 compatibility decision gate** | 判断是否需要改 B5 read-only models | 控制边界 | 如果 product bundle 是 pure superset,则不改 B5;若新增 optional field,MINOR only | 绝不加 POST | 破坏 B5 | compatibility note |
| **M7.6 Export fixture tests** | export bundle 被 B5 读取 | 防 drift | facts match DB;B5 route scan still pass | 不依赖 UI | fixture 维护成本 | tests |
| **M7.7 Operator export UI** | detail 页 export button | 完成 product → evidence | export status + B5 link | 不直接写 B5 | 用户误解 B5 是 writer | UI |
| **M7.8 End-to-end demo runbook** | Operator → Export → B5 Review | 组合演示 | 本地 runbook | 不上云 | 路径问题 | runbook |
| **M7.9 DB role/grant hardening optional** | app role 撤销 audit update/delete 权限 | 更强 append-only | local 可选 | 不阻塞 demo | migration 权限复杂 | hardening doc/migration |

### M7 完成标准

```text
incident completed in Operator Console
  => export bundle
  => evidence_exports row created
  => B5 Evidence Console can read exported bundle
  => B5 remains GET-only
  => exported facts match DB records
```

---

## 11. Milestone 8 — Portfolio Packaging

### M8 目标

整理成 portfolio-grade product demo。

RFC 明确建议 portfolio track 不应等所有工程结束再做,而应并行准备 README、架构图、8-10 分钟 demo script、screenshots、roadmap summary 和 system design doc。

### M8 coding/documentation slices

| Slice | 做什么 | 目的 | 标准/要求 | 限制 | 风险 | 交付 |
|---|---|---|---|---|---|---|
| **M8.1 Product README** | 外部读者入口 | 快速理解 | product story + run command + screenshots | 不夸大 production | claim 过度 | `README_PRODUCT.md` |
| **M8.2 System Design Doc** | 工程叙事 | 展示架构能力 | Path A/B/C/P、DB vs bundle、truth types | 不写成论文 | 太长 | `SYSTEM_DESIGN.md` |
| **M8.3 Architecture Diagrams** | 可视化 | 面试/展示 | local architecture、data flow、truth separation | 不复杂 | 图文不一致 | diagrams |
| **M8.4 Demo Script** | 8-10 分钟录屏 | 演示闭环 | stockout incident → decision → outcome → export → B5 | 不展示未完成 | 翻车 | `DEMO_SCRIPT.md` |
| **M8.5 Local Runbook** | 降低运行成本 | reviewer 可跑 | docker compose、seed、ports、troubleshooting | 不要求 API key | 环境复杂 | `LOCAL_RUNBOOK.md` |
| **M8.6 Screenshots** | portfolio 素材 | 可视化成果 | queue/detail/decision/audit/export/B5 | 不含敏感数据 | 截图过时 | screenshots |
| **M8.7 Safe Claims Doc** | 防止过度包装 | 可信表达 | local prototype, synthetic demo, no real ERP, no cloud prod | 不贬低项目 | 叙事模糊 | `SAFE_CLAIMS.md` |

### M8 完成标准

项目能以三种叙事讲清楚:

1. **Industrial product narrative**:incident queue、human approval、audit trail、configurable twin、local product demo;
2. **Engineering narrative**:FastAPI、Next.js、PostgreSQL、schema contracts、tests、Docker Compose、boundary enforcement;
3. **Research narrative**:governed generative decision system、dual-track truth、calibrated autonomy、deterministic replay、human-AI collaboration。

---

## 12. 更新后的 Cross-cutting Tests

| 测试 | 最早加入 | 目的 |
|---|---|---|
| B5 GET-only route scan | M0/M1 | 防止 B5 写路径污染 |
| No forbidden file mutation test | M1 | 防止写 `data/cases` / research core |
| Migration rebuild test | M1 | clean DB 可重建 |
| Seed test | M1 | seeded users + stockout incidents 可生成 |
| Incident create + audit test | M2 | 每次创建都有 audit |
| Append event test | M2 | event history append-only |
| Human decision test | M2 | signed decision + audit |
| Audit DB trigger test | M2.10 | `audit_logs` update/delete 被拒绝 |
| RFC field mapping test/docs check | M3 | schema 不偏离 RFC truth semantics |
| Recommendation immutability test | M3 | override 不改 GovernanceTruth |
| Policy gate test | M3 | high-risk stockout → HUMAN_REQUIRED |
| Prompt registry test | M3.9 | prompt metadata 存在 |
| Demo user header test | M4 | `X-Demo-User-Email` 映射 seeded user |
| Execution precondition test | M5 | HUMAN_REQUIRED 不可绕过审批 |
| Outcome not OracleTruth test | M5 | ObservedOutcome 不写入 benchmark |
| CSV/JSON validation tests | M6 | import 可诊断 |
| Export bundle test | M7 | DB facts → bundle facts |
| B5 reads exported bundle test | M7 | B5 read-only 读取 exported evidence |

---

## 13. 第一轮真正开工前的建议

你现在已经有了:

```text
supply-chain-twin-D3_pathc        # 原最终课程/证据基线
supply-chain-ai-control-tower     # 新产品化工作区
```

下一步**不要直接让 Claude Code 写 `backend_ops/`**,而是先做 M0.0 + M0.1 + M0.2:

```text
M0.0 Code Reconnaissance
M0.1 Workspace Baseline
M0.2 Productization Boundary
```

第一轮 Claude Code 任务应该只读真实 repo 结构,输出:

- `docs/product/CODE_RECON_REPORT.md`
- `docs/product/PRODUCTIZATION_BOUNDARY.md`
- `docs/product/FILE_OWNERSHIP_MAP.md`
- `docs/product/CLAUDE_CODE_PROMPT_TEMPLATE.md`
