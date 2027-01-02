---
type: project_topic
status: active
summary: "规范数字的来源状态:哪些是综述、各自待核实什么、原文到手后怎么升级。"
tags: [spec, ucie, sources]
contains: [decision]
created: "2026-10-12"
updated: "2027-01-02"
related: [architecture-invariants.md]
authoring_mode: ai_generated
---
# 规范数字来源

## 当前结论

- **0.16.1(issue #2)起本库读的 16 条里 15 条是 `source: spec`**:spec_sources 对照公开原文(UCIe Consortium Hot Chips 2023 教程、UCIe 1.0 白皮书)逐条核实,
  每条带 `quote` 与 `section`(页码 / 表号)。眼宽 0.65 UI(24–32 GT/s)属实:教程 slide 61 'Channel Specification'。
  只剩 `standard.lane_repair` 是 `source: survey`(两份原文都说标准封装靠宽度降级,没写降到 x8)。表在共享库 spec_sources 的 `ucie.yaml`
  (vendored 在 `src/d2d_link/vendor/spec_sources/data/ucie.yaml`,pin 76f321f(0.19.5 起;0.16.1–0.19.4 是 bbc0ccb,0.16.0 时 d7b4d1e);`d2d_link.spec` 用 `legacy_keys/d2d_link.yaml` 按旧键名接住)。
  `grep -c "source: survey" src/d2d_link/vendor/spec_sources/data/ucie.yaml` = 1(测试断言这条命令的计数)。
- **原始 BER 目标按 封装 × 速率 查表(0.17.0,issue #2 第 2 点)**:`ucie.raw_ber_by_rate` 给标准封装 12 GT/s 起、先进封装 16 GT/s 起 1e-15,其余 1e-27。
  垫片(`spec._raw_ber_tiers`)把它展开成 12 条 `<package>.raw_ber_target@<rate>`,每条是对那一条表的 `ref`(只查,不抄数),走原有的分档查表;
  表外速率(20、40 GT/s)退回不分档的 `raw_ber_target` 1e-27。本库读的条目因此是 16 + 12 = 28 条。
  **坑(0.17.0 漏了,0.17.1 补)**:原先只有眼宽的退回会告警(`off_table_rate`),28 GT/s 落在眼宽区间 `@24-32` 里不算表外,BER 却在任何分档之外、
  悄悄按 1e-27 判 —— 两边的 24 / 32 GT/s 都是 1e-15(spec_sources 验收 issue #2 时指出查表层不告警)。0.17.1 起 `off_table_ber` 单独判:
  键退回了不分档的 `raw_ber_target`、而该封装有 BER 分档时告警(每个 速率 × 封装 一次),报表 `targets.ber.off_table` 置真、Markdown 注明;
  配置自己写了 `target.ber` 不算。
  **原文未覆盖(0.17.2,spec_sources#22 关闭「不加」)**:教程 slide 53 的 BER 表只列 6 个离散速率,UCIe 1.x 也只有这 6 档(28 GT/s 不是 UCIe 速率);
  眼罩能做区间是因为 slide 61 的表头本身写着「24-32Gb/s」,BER 表没有。所以 28 GT/s 这类速率维持退回 1e-27 并告警,告警与报表注明「不是 UCIe 的速率」。
  若要按邻档判,是本库自己的取舍,应作 `assumed` 条目放本地表并注明理由 —— 用户 2026-11-14 选了不做。
  contains: pitfall
  另一条 `ucie.advanced.spare_lanes_per_32` = 2 本库不读(bundled 的 x64 spare 配置 `spare_count: 4` 与之相符)。
- **许可约束(2026-11-14,issue #2 转述)**:UCIe 规范下载页的最终用户许可协议第 (ii) 款禁止把规范(全部或部分)输入任何 AI 系统,也禁止用 AI 分析、解读或从中提取内容。
  本库用 AI 协作,所以**不收、不索要规范原文**;核实只在 spec_sources 用公开材料做,本库只重新 pin。
  分档有两种键:`@<rate>` 精确档与 `@<lo>-<hi>` 闭区间档(0.14.5),同一层里精确档优先、区间重叠即报错。0.14.0–0.14.4 只有 `@24`、`@32`,28 GT/s 落回 0.75 UI(第五次体检)。
  表外速率又不在任何区间里(20、40 GT/s)时退回不分档的那条,并告警一次。
- 升级流程:spec_sources 用公开原文核实并改 `source: spec`、加 `quote` 与 `section` → 本库重新 vendor + pin(`tools/vendor_check.py --strict`)
  → `tests/test_spec_sources.py` 自动要求 quote 非空、`grep -c "source: survey"` 等于未核实条数 → 指纹逐位不变(只换标签不动数)→ LOG 记一条。
  0.16.0 前的流程是"用户把原文贴进 `cairn/Reference/`",与上面的许可约束冲突,已作废。
- **分档(0.13.5;0.13.10 定了优先级)**:目标按 `<package>.<key>@<rate>` → `<package>.<key>` → `<key>@<rate>` → `<key>` 查表(`spec.survey_tiered`)。
  封装压过速率:标准与先进封装是两套电气规范,封装自己的数在每个速率都成立,除非该封装另给了那个速率的数;只给速率的条目是封装没说话时的退路。
  原文的眼罩若按速率档 / 封装给数,就加对应的分档条目(如 `standard.rx_eye_width_ui@32`,`source: spec`),只接管那一档;
  没写到的档继续落到综述的通用值。报表的 Targets 表多一列 table key,GUI 的未核实输入卡按这个 key 取出处。
  0.13.5 时没有分档条目;0.14.0 起有速率区间 `rx_eye_width_ui@24-32`(0.16.1 起 spec),还没有封装分档条目。

## 规范数字进入模型的地方(里程碑 3)

- `standard.bump_pitch_um` / `advanced.bump_pitch_um` 的中值是耦合线串扰估计的默认 lane 间距(`channel/coupled.py::trace_pitch_um`),
  报表与示例打印 `pitch 115 um (source: spec)`(0.16.1 前 survey);配置里显式给 `channel.trace_pitch_um` 时标 `config`。
- `data_rates_gtps` 是示例 07 的扫描轴。

## 决策记录

- **2026-11-14(0.17.0,issue #2 第 4 点)quarter-rate 时钟补出处,默认不变**:`ucie.forwarded_clock` 的 note 记了 24 / 32 GT/s 另有 rate/4 一档(4 路交织)。
  `forwarded_qdr`(0.15.0)这个方案因此有公开出处;实现细节仍是 source: model(`cairn/forwarded-clock.md`)。bundled 配置仍用 DDR。顺手修了报表 / GUI 对 QDR 也打印「GHz DDR」与半速率时钟。
- **2026-11-14(0.17.0,issue #2 第 3 点)发送摆幅取下限 0.4 V**:原文(教程 slide 56)0.4 V 是最小摆幅,另强烈建议上限 < 0.85 V。
  用户选保留 0.4 V:bundled 配置与 `TxConfig.swing_vpp` 默认都是最坏情况的判定;0.85 V 只是建议的上限,不进判定、不进表外的默认。
  `tests/test_spec_sources.py::test_bundled_configs_stay_inside_the_survey_envelope` 仍断言配置摆幅等于表值。
- **2026-11-14(0.17.0,issue #2 第 1 点)眼罩口径:保留含抖动的比法,标明比规范严**。原文的眼罩是信道合规判据(无噪、无抖的行为级 TX/RX 看信道自己的眼);
  本库的眼含时钟路径残余抖动、收端噪声与串扰。用户选保留(设计裕度口径),不另算信道眼;`report.MASK_CRITERION` 进报表 JSON(`mask_criterion`)、Markdown 的 Targets 节与 GUI 判定卡。
  后果:本库的「不过」不等于不合规 —— x5 耦合 0.593 UI(1e-15;0.20.0 起配置带 32 GHz 前端极点;此前平坦前端 0.643;1e-27 时 0.572)是含抖动的眼。
- **2026-12-31(0.19.5,spec_sources#83)重新 pin 到 spec_sources@76f321f**:本库 2026-12-27 报回「slide 57 的 Phase-1 / Phase-2 是两根时钟线各自的相位」,上游重读公开教程后同意,三条请求都做了。
  vendor 的三个文件里只有 `data/ucie.yaml` 的内容变(18 → 20 条:spec 18 / survey 1 / derived 1),原有条目的值与单位一条没动,指纹 4319 个值逐位不变。
  `ucie.forwarded_clock` 的 note 与 quote 改写(本库测试钉住的那段 quote 原样留着);新增 `ucie.forwarded_clock_by_rate`(spec:那张表按速率读,速率 / 4 的一档在 `quad_*` 字段)
  与 `ucie.forwarded_clock_phase_ui`(derived:两档的两根线都相隔 1 UI)。本库:`spec.forwarded_clock_table()` / `quarter_rate_gtps()` 按键读(只查,不抄数),
  引擎里写死的 `QUARTER_RATE_GTPS = (24, 32)` 删掉;测试断言配置按方案推出的时钟频率(速率 / 2、速率 / 4)在表列的每个速率上等于表值。
  上游在 note 里照实写了原文**没有**说的三件事:角度相对谁(「Phase-1 在眼中心」是 slide 58 时序图上读出来的)、速率 / 4 时每一相自己是不是差分、slide 57 与 58 没有互相指明(见 `cairn/forwarded-clock.md`)。
- **2026-11-14(0.16.1,issue #2)重新 pin 到 spec_sources@bbc0ccb**:15 条 survey → spec,值与单位一条没动,指纹 3597 个值逐位不变,
  报表与示例的出处标签从 survey 变 spec;GUI 的来源 chip 改取表条目自己的标签(此前写死 survey)。issue 的四个判定点(眼罩口径、32 GT/s 原始 BER、
  发送摆幅、quarter-rate 时钟)另起提交,见 ROADMAP P1 #1。另:旧 cite 说"白皮书写 BER < 1e-27",是错的(白皮书没写这个数),spec_sources 已改。
- **2026-11-13(0.16.0,issue #1)UCIe 表迁到共享库 spec_sources**:16 条从本库 `data/spec/ucie_survey.yaml` 迁进 spec_sources 的 `data/ucie.yaml`(键 `ucie.*`),
  本库 vendor + pin(d7b4d1e),`d2d_link.spec` 用 `legacy_keys/d2d_link.yaml` 按旧键名接住。理由:同一批外部数字被多个库(mmw60_trx、fmcw_radar…)引用,
  一处核实、各库重新 pin。代价:改数要先改 spec_sources 再重新 vendor;本库的守卫只数 survey,spec_sources 的 `audit_tags` 四个标签都数(已加进测试)。
  `model_presets.yaml` 是本库自己的取舍(`source: model`),不迁。

- 规范数字不进代码:`TargetConfig` 字段默认 None,运行时按 package 与速率分档解析成 `(value, source)`(0.13.5 起 `target_keys` 给出答话的表 key),结果行打印 `source: xxx`。
  配置里显式写的值标 `source: config`,是配置自己的主张。
- `PACKAGE_RLGC` 是模型参数,不是规范数字,不进这张表;reach / pitch / 模块宽度进表。
- 段 2 起模型参数有自己的表 `src/d2d_link/data/spec/model_presets.yaml`(32 条,全部 `source: model`,带 cite 与 note):R_dc、R_skin、tanδ、G、Z0、
  w、h、ε_r、行为级 FEXT 电平,两种封装各一套。L、C 由 Z0 与 Hammerstad ε_eff(w, h, ε_r)推出 —— 之前 `PACKAGE_RLGC` 自带的 L、C 隐含
  ε_eff 3.94 / 5.75,与叠层的 ε_r 3.5 / 3.3 矛盾(体检 #3)。`grep -c "source: model"` = 32(0.20.0 起含接收前端带宽 `rx_bw_hz` = 32 GHz 一阶极点(0.20.1 前写成 `rx_bw_over_nyquist` = 2.0),两种封装各一条,用户 2027-01-01 定、噪声口径留在采样点;0.13.3 起含第二邻串扰偏移 −12 dB;0.13.11 起含时钟路径抖动:数据 / 时钟路径白抖 200 fs、树 100 fs、路径漫游 200 fs、漫游拐角 1 MHz,各两种封装 —— 2026-11-05 检索未找到片上 D2D 路径的公开实测值,cite 里写了最近的参照与没读到的原文);`tests/test_spec_sources.py` 守着两张表互不混放。
- **眼罩分档(0.14.0,用户 2026-11-05 决定采用)**:`rx_eye_width_ui@24-32` = 0.65 UI(0.14.5 前是 `@24` / `@32` 两条)(source: survey),出自一篇 2025 年 UCIe 48/64 GT/s 分析论文
  (ResearchGate 395249532)对规范的转述:"4–16 GT/s 要求 EH/EW = 40 mV / 0.75 UI,24–32 GT/s 为 40 mV / 0.65 UI"。只读到检索摘要,论文与规范原文都未读,**未核实**。
  **更正(0.16.1)**:spec_sources 用 Hot Chips 2023 教程 slide 61 核实,0.65 UI 属实,条目改 `source: spec`;判定不变。
  它翻转了四个 bundled 配置的判定(x1 / x16 模块 / x16 repair / x64 spare 由不过变过),x5 仍不过;原文若仍是 0.75,删这一条(0.14.5 起合成 `@24-32` 一条)即回到 0.13 的判定。
  **更正(第七次体检)**:0.65 UI 0.16.1 起已核实,这个条件句不再成立;且 1e-15 下即使回到 0.75 UI,x1(0.753)、x64 spare(0.768)仍过,x16 模块(0.739)、x16 repair(0.721)与 x5 不过。
  **更正(0.20.0)**:上一句写于平坦前端;此前 x1 0.783、x16 模块 0.764、x64 spare 0.777 仍过、只有 x16 repair 0.744 与 x5 不过。配置带 32 GHz 前端极点后 x16 模块掉到 0.75 UI 以下,x1 只高出 0.003 UI。
- 敏感性:`tools/budget_report.py --sensitivity` 对每条估计 ±20%(dB 值与剖面整体平移 ±3 dB;0.13.3 起含配置里的抖动值;眼罩目标 ±10 mV / ±0.05 UI)重跑,表里标出翻转结论的参数。
  **0.20.0(配置带 32 GHz 前端极点;原始 BER 按速率表,32 GT/s 1e-15;示例 13)**:x1 +0.159、x16 模块 +0.137、x16 repair +0.109、x64 spare +0.182,**什么都不翻**
  (最近的都是目标 0.70 UI:+0.076 / +0.056 / +0.029 / +0.097;其次 x1 与 x16 模块是 Z0 40 Ω +0.111 / +0.104,x16 repair 与 x64 spare 是 PLL 剖面 +3 dB +0.067 / +0.156)。
  前端带宽自己是一行:0.20.0 起它是配置里写明的 `source: model` 预设(`rx_bw_hz` = 32 GHz),敏感性行叫 `rx_bw_hz`、±20 %:
  25.6 GHz 一侧 +0.138 / +0.118 / +0.092 / +0.174,38.4 GHz 一侧 +0.171 / +0.149 / +0.118 / +0.185,都不翻;x5 是 −0.112 / −0.071。
  **x5 耦合 −0.087,只被一个旋钮翻**:介质 24 µm +0.004(最近不翻:目标 0.60 UI −0.011、bump 间距 138 µm −0.015、ε_r 2.8 −0.041、R_skin −20 % −0.066)。
  **更正(0.20.0)**:0.17.0–0.19.8 这里写的是平坦前端的数 —— 此前 x1 +0.205、x16 模块 +0.175、x16 repair +0.144、x64 spare +0.195 什么都不翻;
  此前最近的都是目标 0.70 UI:+0.119 / +0.091 / +0.063 / +0.109;此前 x16 repair 的 PLL 剖面 +3 dB 是 +0.101、平坦前端的 32 GHz 一侧是 +0.109 —— 那一侧就是今天的名义值;
  此前 x5 耦合 −0.010 被八个旋钮翻:数据路径白抖 −20 % +0.004、Z0 60 Ω +0.005、PLL −3 dB +0.005、R_skin −20 % +0.008、ε_r 2.8 +0.025、bump 间距 138 µm +0.043、介质 24 µm +0.057、目标 0.60 UI +0.072。
  此前的结论「x5 离过线只差 0.007 UI(相对裕度 −0.010)、八个估计里任何一个偏一点就过」只对平坦前端成立:前端极点让 x5 的眼宽掉了 0.050 UI(此前 0.643、现在 0.593;x1 同样的极点只掉 0.030 UI;x5 最差 lane 采样点上的串扰 RMS 实测随前端变窄而升),现在只有介质厚度一个旋钮够得着。以下是 1e-27 时的历史数。
  0.13.3 重跑:x1 名义裕度 −0.055、x16 模块 −0.051 —— **只有眼宽目标翻转**(0.70 UI 时 +0.013 / +0.017);当时离翻转最近的估计是 PLL 剖面 −3 dB(−0.024 / −0.031)
  与数据路径白抖 −20 %(−0.037 / −0.032)。x5 耦合 −0.214,什么都不翻(最近的是介质厚 24 µm −0.140、bump 间距 138 µm −0.154)。
  0.14.1(0.65 UI 分档 + 受害方直通 cos):当时 x1 +0.091 不翻;x16 模块 +0.066,当时只有目标 0.70 UI 翻(−0.010);x5 −0.121 不翻(最近:目标 0.60 UI −0.047、介质 24 µm −0.054;0.14.0 时 −0.115 / 介质 −0.052)。
  0.15.2:平坦前端也进敏感性(一侧 32 GHz 一阶极点):当时 x1 +0.037、x16 模块 +0.021、x64 +0.075 不翻,当时 x16 repair −0.014 翻,x5 −0.207。0.20.0 起前端写进配置,这一行改成上面的 `rx_bw_hz` ±20 %;没写 `rx.bw_hz` 的配置仍得到「平坦」这一行。
  0.14.2 起这些数由示例 13 打印(期望输出受 accept 闸门守),x1 另有测试钉住;x16 repair +0.028 被目标 0.70 UI 与 PLL 剖面 +3 dB 翻,x64 spare +0.093 不翻。
  0.13.6(FEXT 改成攻击方导数)后:x16 模块 −0.076,眼宽目标 0.70 当时也不翻(−0.010),最近的是串扰 −33 dB / 剖面 −3 dB(−0.057);x5 −0.233(介质 24 µm −0.178);x1 不变。
