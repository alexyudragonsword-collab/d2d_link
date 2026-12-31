---
type: project_topic
status: active
summary: "段 8 的浏览器 GUI:报告即界面的设计决定、铁律 1 的守法、长任务怎么排队、哪些是有意不做的。"
tags: [gui, dash, report]
contains: [decision, lesson]
created: "2026-10-13"
updated: "2026-11-03"
related: [architecture-invariants.md, engines.md, spec-sources.md]
authoring_mode: ai_generated
---
# 浏览器 GUI

## 当前结论(G1,0.11.0)

- **页面就是报表**:`d2d_link.report`(从 `tools/budget_report.py` 搬进包,CLI 只剩入口;指纹逐位相同)的 dict 按"什么决定判定"的顺序渲染:
  标题句 → 1 Verdict → 3 Clock-path jitter → 5 Lanes & repair → 6 Crosstalk → 7 Receiver(2 What flips、4 Eye & bathtub、附录 sweeps 在 G2 / G3)。
  导出的 Markdown 与 CLI 输出逐字相同(`tests/test_gui.py::test_export_markdown_is_the_cli_report`)。
- **标题句里带下划线的值是控件**(封装、速率、长度、lane 数、串扰模式、布线):改一个 = 一条 override + 入队重跑;旧页面置灰保留到新结果落地。
  抽屉 "All fields" 由 `config/form.py::SECTIONS` 生成,改动只写 overrides、按 Re-run 才跑(当时 93 个字段、0.12.5 是 96 个,逐个自动重跑会刷爆队列)。
- **铁律 1 在代码里怎么守**:`gui/` 只 import `config`、`config.form`、`config.loader`、`engine`(`run_link`)、`report`、`spec`、`clock.forwarded`(worker 里建闭式预算)、
  `channel.coupled.describe`;`test_gui_imports_only_the_public_surface` 用 AST 扫每个文件。worker(`gui/jobs.py::execute`)返回纯 dict(可 pickle、可 JSON),
  页面永远拿不到 `LinkResult` 对象。
- **铁律 5 在页面上**:每个规范 / 模型数带来源 chip(survey 紫、model 橙、yaml 蓝、default 灰、override 琥珀、spec 绿;0.16.1 起目标与 bump 间距多是 spec,`gui/state.py::source_of` 取表条目自己的标签);右栏"未核实输入"列出判定依赖的 survey 条目与 cite。
- **长任务**:`JobManager` = `ProcessPoolExecutor(2)` + 按 (kind, 配置哈希, 参数) 的结果缓存;页面 `dcc.Interval` 1 s 轮询,回调永不阻塞;`workers=0` 内联跑(测试)。
  注意两个 0 意思相反:GUI 的 `--workers` 是任务池,0 = 不起进程、就地跑;配置里的 `sim.workers` 是一次运行里各 lane 的进程数,0 = 每核一个。两者相互独立(第八次体检)。
  ETA 按同 kind、同 lane 数的历史平均。
- 耗时基准(空闲机器):x1 1.6 s、x5 耦合 21 s、x16 29 s、bundled x64(无串扰、去重)0.9 s。

## G2(0.11.0)

- 三种任务 kind:`run`、`sensitivity`(`report.sensitivity(progress=)`,进度经 `multiprocessing.Manager().dict()` 回到页面)、`rate_sweep`
  (当前配置 × 规范表的 6 个速率档)。同一 (kind, 配置哈希, 参数) 排队中的任务不重复提交。x16 的速率扫描 6 × 37 s = 222 s(内联测量)。
- lane 平面图不画真实 bump map(仓库里没有):一维物理编号,每格一个按比例的眼六边形 + 目标 mask;攻击 lane 来自 worker 结果
  (`engine.lanes.aggressors_of` 的物理编号),页面不自己推邻接(铁律 1)。
- 浴盆图把 log10 BER 截到 −60:再深处的数值由抖动核最外节点决定,不是物理量(段 3 的结论),画出来只会误导。
- Plotly 图只在三处(浴盆叠图、Inspector 小浴盆、tornado);平面图、速率矩阵、预算条全是 CSS,x64 的 68 格不卡。

## G3(0.11.0)

- `sweep` kind 的三条轴来自示例 01 / 04 / 02 的网格(`SWEEP_AXES`),每点一次 `run_link` 加闭式残余;x1 的 tracker 带宽扫描与示例 01 同数(0.11:0.774 → 0.913 UI;0.12.0 因果线 0.761 → 0.891;0.13.0 0.709 → 0.887)。
- Compare with:另一个场景的运行按需入队(同一配置哈希只排一次),落地前显示"running",不阻塞本页。
- 磁盘缓存只存 worker 返回的纯 dict(JSON),文件名 `<kind>-<配置哈希>-<参数哈希>.json`;写入走临时文件再 replace;写不了就当没有缓存。
  缓存不跟库版本走 —— 数字会变的版本(性能轮那种)要手动清 `~/.cache/d2d_link/gui`,记在 docs/gui.md。
  (更正,段 10:缓存文件已带库版本号,别的版本写的自动忽略;这句只对 0.12.1 之前成立。)
- 字符串 id 的 Input 只用于**初始 layout 里就有**的控件(顶栏按钮、tick);栏里渲染出来的全部用模式匹配 id —— 左栏在第一次回调之前是空的,`compare-with` 用字符串 id 时整页空白(G3 第一次截图)。

## 段 10:健壮性(0.12.1)

- 回调主体搬到 `App.handle(trig, inputs_list)`,Dash 回调只剩一行;`App.render_keys()` 给页面 / 右栏 / 抽屉各一把键,tick 只重绘键变了的输出(全不变 → 全 `no_update`,HTTP 204)。
  运行中任务的秒数只进右栏的键,所以跑任务时每秒只重绘队列卡。`wake` 间隔(5 s)+ 客户端回调把 `document.hidden` 写进 `tick.disabled`。
- 失败:`JobManager.latest_failed(h)`(最新一个该配置的任务是 failed 才算)→ 页面横幅 + This page 状态;`current_result` 对"不是当前配置的结果"一律标 stale(以前只在有 pending 时标)。
  `BrokenProcessPool` → `_revive_pool()`,错误文本说明 worker 死了。
- 缓存文件 `{"version", "result"}`,版本不同或没有版本键就当没有。
- 编辑:`apply_edit` 把转换与 schema 校验都包进 try,拒绝原因进 `edit_error`;`form.values_to_overrides` 对 int 字段拒绝非整数(以前 `int(4.5)` 静默成 4)。
- 场景栏:`App.scenario_hashes()`(按 mtime 缓存每个文件的配置哈希)→ `manager.latest_done(h)`。
- 导出按钮改模式 id `{"type": "export", "name": md|json|yaml}`,回调里用 `_clicked` 过滤重建触发;`atexit` 与 `main` 的 `finally` 调 `shutdown()`。
- 可访问性:可点 Div 加 `role=button tabIndex=0`,`assets/keys.js` 让 Enter / 空格触发 click;`:focus-visible` 轮廓;`@media (max-width:1100px)` 单栏。

## 决策记录

- Dash 锁 `>=3,<5`(PyPI 4.4.1):Dash 4 的 Dropdown 换成了 `button.dash-dropdown` 结构,行内控件的 CSS 针对它写;不用 dash-bootstrap / dash-mantine,
  一个 `assets/light.css` 够了(段 10 加了 `assets/keys.js` 做键盘激活)。只做浅色。
- 页面语言英文(与报表、导出同文),文档中文。
- 不用 Dash background callback(要 diskcache / celery):自管进程池更小、可测,也便于以后多用户时换成服务。
- `apply_overrides` 的类型转换没加:表单层 `values_to_overrides` 已经按字段 kind 转换,GUI 走它;CLI / API 的 overrides 仍要求正确类型。
- Opus 实跑纠正的三条记录(x5 耦合敏感性无单个翻转、x16 / x5 耗时 29 / 21 s、"x64 五分钟"只在开串扰时成立)已改进 ROADMAP / engines.md。

## 教训

- 段 10 之前 `current_result` 在"没有 pending 任务"时把上一个结果当成当前配置的结果返回(stale = False):改抽屉字段不跑,页面照常亮着旧数。
- 进程池的 `future.cancel()` 对已开始的任务永远返回 False,按钮摆在那里就是谎话;只给排队中的任务按钮。

- Dash 回调的 Input 若是字符串 id 且此刻不在 layout 里(随结果出现的按钮),客户端 ReferenceError、整页空白;模式匹配 id 没有这个检查。
- 每次改 Python 都要重启服务;CSS 不用。截图前看 PNG 大小(十几 KB 就是空白页),或 `--dump-dom` 找关键字。

- `python -m d2d_link.gui.app` 第一次静默退出:忘了 `if __name__ == "__main__"`,日志一行都没有。
- 无头 Chromium 的完整版 `chrome --headless=new` 只渲染约 910 px 高(视口比窗口少 90 px);截图用 `headless_shell` 或把窗口加高再裁。
