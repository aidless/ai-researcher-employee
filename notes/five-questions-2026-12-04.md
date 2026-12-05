# 五问 · ai-researcher-employee（2026-12-04, full 级）

- 底物：`771543e ci: pr-checks 去掉假绿…`（工作树干净起步），改动后见文末 commit。
- 题面：`python3 scripts/five_questions.py prompt --project ai-researcher-employee`。
- 规模：12 个 py 文件，**494 行**（改动前）/ **600 行**（改动后，含新增 4 个测试函数与 `--real` 分支）。
- 测试与验收（每步实测，命令逐字）：
  - `python3 -m pytest tests/ -q` → 改动前 `8 passed in 0.18s`；改动后 `14 passed in 3.51s`（新测试含 subprocess 跑 CLI）。
  - `python3 eval/run_cases.py` → `20/20 cases passed`（改动前后皆 20/20）。
  - `python3 eval/run_cases.py --selftest` → `19/20 cases passed`，`失败归因（按 axis）：models/idea: 1 条 —— MDL-01`，末行 `SELFTEST: 期望变红；若上面仍全绿则这套题无效` —— 自检按设计变红，**没有**被改成绿。
  - 机器护栏：`python3 scripts/resource-guard.py --check` 本轮返回 `exit=2`（机器在阈值上），因此全部命令都是亚秒到十几秒的 CPU 单线程任务，未起大循环。

---

## 第 1 节 · 性能提升 100 倍

**裁决：不采纳 100×（工作负载不匹配）；已修真实瓶颈，实测 18.8×。**

**基线（改动前，命令 + 原始输出）**
```
$ for i in 1 2 3; do /usr/bin/time -f "wall %e s maxrss %M KB" \
    python3 run_employee.py --log /tmp/emp_log$i.jsonl >/dev/null; done
wall 0.41 s maxrss 21184 KB
wall 1.07 s maxrss 21144 KB
wall 0.40 s maxrss 21144 KB
$ /usr/bin/time -f "wall %e s maxrss %M KB" python3 eval/run_cases.py
wall 0.52 s maxrss 22136 KB   (第二次 0.52 s / 22204 KB)
```
**热点定位**：`employee/journal.py:14-27`（改动前）——`append()` 每写一条就把**整个日志文件重读一遍**，只为拿最后一行的 `hash` 当 `prev`，所以 N 条 append 的总读量是 O(N²)。实测规模曲线（同一台机、单线程）：
```
append N entries -> total s, ms/entry:
200  -> 0.495 s   2.4728 ms/entry
400  -> 2.410 s   6.0238 ms/entry
800  -> 10.201 s 12.7514 ms/entry
1600 -> 46.800 s 29.2498 ms/entry     (首次探针；随后同负载复测 14.618 s)
scaling factor 800->1600: 2.29 (linear=1.0, quadratic=2.0)
```
**落地改动 1**：新增 `employee/journal.py:14-32 _tail_hash()`，从文件尾按 4 KiB 块反向读，凑够「最后一条完整行」即停（O(末行长度) 而不是 O(文件)）；`append()` 改用它取 `prev`。

**同刻 A/B（旧实现 = `/tmp/journal_old_run.py`，即改动前 `journal.py` 副本；两者交错跑，各 1600 条）**
```
old: 14.618 s verify=(True, 1600)
new:  0.779 s verify=(True, 1600)
```
→ **18.8×**（`14.618 / 0.779`）。单次 episode 只有 5 条 append：`5 appends after: 0.0008 s`（改动前约 0.9 ms）。

**等价性（改动安全性判据，不是「我觉得一样」）**
```
first 50 entries identical (prev+hash): True
old verify on new file: (True, 1600) | new verify on old file: (True, 50)
```

**为什么不采纳 100×**：端到端 0.41 s 里绝大部分是解释器启动 + `yaml` 导入（`employee/pipeline.py:11` 在函数内 import），**不在 append**；把 append 从 O(N²) 修到 O(N) 只让这份 5 条记录的 episode 从 ~0.9 ms 变成 0.8 ms，肉眼不可见。18.8× 只在 N=1600 这种「日志已经很长」的场景成立；要 100× 需把 N 再放大一个量级（按 O(N²)→O(N) 的比值线性增长推算 N≈8500，**该点是预测、未测量**）。而本仓的工作负载由 `configs/employee.yaml:10 seeds_per_stage: 2` × 4 阶段固定，一次 episode 永远 5 条。

**剩余瓶颈**（未改，写清依据）：真跑路径每次 trial 起一个 `python3` 子进程（`employee/worker.py:26-29`），单集 8 次；接真 LLM 后主导项会变成网络延迟，不是本地计算。

---

## 第 2 节 · 删掉一半代码、保留所有功能

**裁决：不采纳。生产代码里可证安全的死代码是 0 行（0%），删「一半」必然删功能或删测试。**

判据（AST，命令 + 输出）：
```
module-level defs: 30  total py lines: 507
orphans (zero references anywhere): [
 ('tests/test_journal.py','test_journal_append_verify',4,9,6),
 ('tests/test_journal.py','test_journal_tamper_detected',12,18,7),
 ('tests/test_pipeline.py','test_pipeline_fake_all_promoted',9,14,6),
 ('tests/test_pipeline.py','test_pipeline_hold_on_flat',17,23,7),
 ('tests/test_gates.py','test_seeds_gate',9,13,5),
 ('tests/test_gates.py','test_direction_gate_noise',16,21,6),
 ('tests/test_gates.py','test_direction_gate_unknown',24,26,3),
 ('tests/test_gates.py','test_budget_gate',29,31,3)] lines: 43
duplicate defs: []
```
- 8 个「零引用」全是 `tests/` 里的 `test_*`：pytest 按名字发现，不是死代码；把它们算进「可删」就是**删测试凑数**（题面通用约束第 2 条明令作废）。
- 生产侧孤儿 = **0**；重复函数体 = **0**。
- 唯一 0 行文件 `employee/__init__.py`（包标记，删了 import 就断）；`eval/run_cases.py`（160 行）是评测门，删了等于删验收。
- 因此本条的真实结论是：**「删一半」在这个仓不成立**，可删上限 `0 行 / 494 行 = 0%`；本轮**没有**为了凑数删任何东西（`git diff --stat` 只有 +85/−16，且全部是修复与新测试）。

---

## 第 3 节 · 边界条件与逻辑漏洞

枚举方法：输入域（度量值/配置/Idea 字段）→ 并发（多进程写同一 journal）→ 失败注入（崩溃半行、坏行、超时、空脚本）→ 资源上限（日志规模）→ 时序（写-读交错）→ 权限（谁能改 journal）。逐类实测如下，**修了 4 条，记录 2 条不修**。

**(1) `--fake` 是死开关：real 路径从 CLI 不可达（已修：新增 `--real`）**
`run_employee.py:31` 原文 `summary = run_episode(idea, cfg, a.log, fake=a.fake or True)` —— `or True` 让 `--fake` 永远为真。复现：
```
$ python3 run_employee.py --log /tmp/f1.jsonl      # 不带 --fake
{ "idea": "demo-gated-pipeline", ...
$ grep -o '"fake": [a-z]*' /tmp/f1.jsonl | head -2
"fake": true
```
`run_employee.py --help` 里 `--fake` 也没有 help 文本，与 `README.md:96`「CLI 入口（--fake / --verify / --config）」和 `README.md:109`「真实跑需要接通 worker 的 LLM 调用」相矛盾——**真实路径根本走不到**。
修法（最小且不改默认行为）：`run_employee.py:21-22` 加 `--real`，`run_employee.py:32` 改 `fake=not a.real`（默认仍 fake，显式 `--real` 才真跑）。修后实测：
```
$ python3 run_employee.py --real --log /tmp/real.jsonl
 "s2_baseline_tune": { "promoted": false, "reasons": [ "seeds 0<2 (need 2)" ] }
 "s3_explore":       { "promoted": false, "reasons": [ "seeds 0<2 (need 2)" ] }
```
即 real 路径可达了，并立刻暴露出第 (2) 条：空代码 → 0 个度量 → 三阶段全 HOLD。回归锁 = `tests/test_cli.py::test_cli_real_flag_reaches_real_path`（修前会红：`summary["fake"] is False` 断言失败）。

**(2) 即使接通，real 分支收到的也是空代码（已记录，未修）**
`employee/pipeline.py:22` 把 `""` 当 `code` 传给 `run_trial`。复现：
```
real trial with empty code -> TrialResult(stage='s2_baseline_tune', seed=1, metric=None, note='rc=0', llm='real')
```
注意 `note='rc=0'`：`employee/worker.py:32` 把「进程返回 0」与「拿到度量」混进同一个 `note`，空脚本 rc=0 但 metric 为 None，读日志的人会误以为成功。修法不是一行：需要 idea → 每阶段实验代码的映射（`employee/models.py` 的 `Idea.experiments` 目前完全没被 pipeline 使用），进待办。

**(3) token 预算闸是装饰闸（已记录，未修）**
`employee/manager.py:19` 用 `tokens_used` 判预算，但 `employee/pipeline.py:28` 调 `should_promote(trials, prev_stage_trials, cfg)` **不传 `tokens_used`**，于是永远用默认 0：
```
should_promote with tokens_used=0, budget=10:      (True,  [... 'tokens 0<=10'])
should_promote with tokens_used=10**9, budget=10:  (False, [... 'HOLD: tokens 1000000000>10'])
pipeline calls should_promote with tokens?: False
```
闸本身有效，只是没人喂数；而 `README.md:28` 宣称「阶段晋升必须过三闸：min_seeds / 指标方向与噪声底比较 / token预算」——文档承诺了代码没做的事。修它需要 worker 真返回 token 消耗（real 路径还没有），不是几行。

**(4) `METRIC: inf` 能让阶段晋升（已修，双层）**
`employee/worker.py:38-46 _parse_metric` 原样 `float(...)`，`inf/nan` 直接进模型；`employee/gates.py:10` 的种子闸只判 `metric is not None`。复现（修前，绕过解析直接构造）：
```
inf metric -> should_promote: (True, ['seeds 2>=2', 'delta inf > floor 0.005', 'tokens 0<=200000'])
```
修法：`worker._parse_metric` 加 `math.isfinite` 过滤（非有限值 → `None`），`gates._measured()` 作为第二道（`gates.py:9-11,19-20`）。修后：
```
parse nan: None | inf: None
inf via gate now: (False, ['seeds 0<2 (need 2)'])
```
新增测试 `tests/test_worker.py::test_parse_metric_rejects_non_finite`、`tests/test_gates.py::test_gates_reject_non_finite_metric`。

**(5) journal 遇到坏行会抛异常而不是给出裁决（已修）**
`employee/journal.py:30-47 verify` 原实现 `json.loads(line)` 裸调。复现：
```
$ printf '{"kind":"a"}\n' > p2 ; journal.verify(p2)
... json/decode.py: JSONDecodeError
```
修后：`missing payload: (False, 0)` / `garbage: (False, 0)`——坏行 = 不可信，返回裁决而不是让调用栈炸掉。

**(6) 崩溃留下的半行会污染后续追加（已修，fail-closed）**
`append` 在文件末尾是半行时，新条目会被**粘在**半行后面，把整个文件变成坏 JSON。修法两处：`journal.py:33-38` 追加前若末字节不是换行先补 `\n`；`journal.py:29-31` `_tail_hash` 遇到半行**拒绝追加**。实测：
```
torn tail verify: (False, 0)
append after torn tail -> RuntimeError : journal tail is corrupt: /tmp/.../t.jsonl
complete-but-no-newline: verify before (True, 1) | after append lines 2 verify (True, 2)
```
（第二种是合法场景：外部写入完整 JSON 但缺换行，现在能正确续链。）

**(7) 尾部截断不可检出（记录，不修）**
```
verify before truncate: True 3 | after dropping last line: True 2
```
append-only 哈希链**固有**：删掉最后 k 行后剩下的仍是合法前缀。修法只能是外部锚点（把 head hash 定期写到 git tag / CI artifact / 另一份只读存储），成本在流程不在代码；本仓 README 声称「`verify` 可离线重放校验」（`README.md:30`），应补一句「不防尾部截断」。**未修**，进待办。

**(8) 并发写同一 journal（已查，本轮未复现出分叉，但无锁）**
8 进程 × 5 次 `append` → `rows 40 verify True 40 forked prevs 0`。与 ai-researcher 的 registry 不同，这里 `verify` **确实**会检 `prev` 是否等于上一行 hash，分叉必被抓；但 `append` 仍是「读-改-写」无 `flock`，两个进程同时读到同一 `prev` 时会写出两个兄弟行——`verify` 能抓，但数据已经坏了。本轮没在 40 行里撞上该窗口，故只记为**理论窗口 + 可检测**，不修。

---

## 第 4 节 · 无限时间重审技术方案

**裁决：采纳 2 条方向，都不需要重写；最贵的决定在于「把 append-only jsonl 当完整性保证」，但它是「可检测篡改」而不是「可检测截断」，且没有单写者约束。**

- **今天重做会怎么设计**：①`journal` 明确单写者语义（`fcntl.flock` + 每次 `fsync`），并把「head hash 外锚」做成一次显式动作（`python3 run_employee.py --anchor` 打印/写入 head hash），让截断可检出；②real 与 fake 拆成两个入口（`run_episode_fake` / `run_episode_real(code_provider, budget)`），而不是一个 `fake: bool` 参数被 `or True` 悄悄改写；③预算闸由 worker 真实返回 tokens 后才能生效（现在 `pipeline.py:28` 不传）。
- **最贵的决定**：把「诚实性」放在文档里而不是类型里。`README.md:53,107-111,124` 反复声明 `--fake` 的数字不是结论，但代码里 `run_employee.py:31` 的 `or True` 让**所有**输出都是 fake，而 summary/journal 只用 `"fake": true` 一个布尔字段自我标注。今天重做会把 `llm: fake|real` 做成**必填枚举 + 测试断言 CLI 能进入 real 分支**（当前没有这样的测试，bug 就是这么漏过去的）。
- **真该改 vs 只是更优雅**：真该改 = (1) 的锚点与 flock、(2) 的入口拆分、(3) 的预算接线（三件都小，但各需新测试）；只是更优雅 = 把 `journal` 换成 SQLite（换来事务与锁，代价是 75 行重写 + 迁移 + `verify` 语义变更，而 Q1 已把 O(N²) 消掉，收益只剩并发/事务，**不划算**）。
- **迁移成本与回滚点**：锚点方案 = 改 `journal.py` 30 行内 + CLI 一个 flag，回滚 = 删 flag；入口拆分 = `pipeline.py:16` 一个函数拆两半，回滚 = 保留 `run_episode(..., fake=)` 包一层。回滚锚 = 本报告记录的两个 commit（本轮 `journal/worker/gates` 修复，后续 `real 路径` 改动）。
- **与 1/2 条交叉**：Q1 的 O(1) append 让「换 SQLite」的价值下降一半（上面已否）；Q2 结论「无死代码可删」说明这个仓的 494 行没有可回收脂肪，任何「重写」都是净增行数，**不该为了优雅重写**。

---

## 第 5 节 · 顶级工程师打磨

只列有判据的差距（现状证据 → 改法 → 验证）：

| # | 现状证据 | 差距 | 改法 | 验证 |
|---|---|---|---|---|
| 5.1 | `Makefile` 全文只有 `.PHONY: eval` + `eval:` 两条，`run`/`verify`/`selftest` 都没有（`make -n verify` → `make: *** No rule to make target 'verify'.`） | 新人只会 `make eval`（= pytest），跑不到 CLI 回放与离线校验 | 加 `run:` / `verify:` / `selftest:` 三个目标，命令逐字取自 README:73-78 | `make run` 输出 summary；`make verify` 打印 `{"verify_ok": true, ...}` |
| 5.2 | 改动前 `tests/` 3 个文件全在测纯函数/管道，**没有一条测试跑 CLI**（`grep -rn run_employee tests/` → 0 命中） | 第 3 节 (1) 的 `or True` 这种 bug 只能靠人眼发现 | **已加** `tests/test_cli.py`：subprocess 跑 CLI，断言默认 fake、`--real` 进 real 分支 | `pytest tests -q` → `14 passed in 3.51s`；两条断言分别覆盖默认与 `--real` |
| 5.3 | `employee/worker.py:32` `note = "ok" if p.returncode == 0 and metric is not None else f"rc={p.returncode}"` | 成功判据把「进程退出码」与「拿到度量」压成一个字符串，空脚本得到 `rc=0` 的**伪成功**读感 | 拆 `note`：`"ok"` / `"rc=0 but no METRIC"` / `"rc=1"` | 第 3 节 (2) 的复现输出随之变成可读理由 |
| 5.4 | `eval/cases.jsonl:20` TST-01 把测试总数**写死**成字符串（本轮加 3 个测试就要手改三次期望：8→10→11→12） | 验收数据与测试清单强耦合，加测试=改验收数据，容易被误当成「改口径」 | 期望改为 `>=N`（下界）或由脚本生成后比对；仍保留「篡改必红」的 selftest | `python3 eval/run_cases.py --selftest` 仍 `19/20`（MDL-01 红） |
| 5.5 | `requirements.txt` = `pytest>=8.0` + `pyyaml>=6.0`，无上界；`pyproject.toml` 无 `dependencies` 字段（只有 `[project]` 元数据） | 复现性弱：装出未来大版本可能行为变化；且 `pyproject` 与 `requirements` 两处依赖声明漂移 | pin `pytest==8.4.2`/`pyyaml==6.0.2`（本机版），`pyproject` 补 `dependencies=["pyyaml>=6,<7"]` | `pip install -e .` 后 `pytest -q` 仍 12 passed |

本轮只做了 5.3 相关的**判据证明**（复现留在第 3 节），没改 `note` 字段格式（会动 journal 里已有的 `note` 语义，需要迁移决策）。

---

## 待办 / 未做

- **优先**：`pipeline.py:22` 空代码 —— `--real` 已让 real 路径可达（第 3 节 (1)），但每个 trial 仍跑空脚本、三阶段全 HOLD；修法 = idea→每阶段实验代码的映射（`models.Idea.experiments` 目前没被用到）。
- **次优**：预算闸接线（worker 返回 tokens）、`note` 三态、`Makefile` 三目标、依赖 pin。
- **方案层**：journal 加 `flock` + `fsync` + head hash 外锚（第 4 节），让截断可检；README 补「不防尾部截断」。
- **未做/做不到**：未统计真接 LLM 后的成本（无 API key，**未测量**）；未在 8 进程并发下撞出分叉窗口（只记录理论窗口）；`eval` 与 `README` 的其余 5 项打磨未动；未 push。
- **一句话**：先修 `run_employee.py:31` 的 `or True` —— 一个布尔默认值就让整个「真实研究员工」的入口变成死路，而 README 有 5 处按「real 路径存在」写的话。
