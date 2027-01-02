---
type: project_topic
status: active
summary: "六条铁律为什么存在、靠哪个测试执行、边界在哪。"
tags: [invariants, architecture]
contains: [decision]
created: "2026-10-12"
updated: "2027-01-02"
related: [forwarded-clock.md, engines.md, spec-sources.md]
authoring_mode: ai_generated
---
# 架构铁律:论证与执行

`AGENTS.md` 列出六条;这里写每条**为什么**、**靠什么守**、**不管什么**。

## 1 配置是唯一真值

- 为什么:D2D 链路的结论随封装、速率、lane 数、时钟方案四个维度变,任何一个散落在示例或脚本里,扫描和对比就不可信。
- 怎么守:`LinkConfig` 冻结(`tests/test_config.py::test_frozen`);未知键报错;`config/form.py::SECTIONS` 与 schema 字段双向一致
  (`test_form_declares_every_field_and_nothing_else`),将来 GUI 从它生成而不新增逻辑;`tests/test_invariants.py` 静态扫描引擎层
  代码(去掉注释与字符串后)不含速率 / BER 目标 / reach 字面量,示例必须 `load_config(`。
- 边界:`PACKAGE_RLGC` 是模型参数预设(不是规范数字),放在 schema 里,可被 channel 字段逐项覆盖。

## 2 前向时钟的抖动跟踪是核心机制

- 为什么:见 `forwarded-clock.md`。一句话:数据和前向时钟出自同一个 PLL,收端看到的是差;把前向时钟当一个"同 RMS 的独立时钟"(ρ = 0),
  就看不见「泄漏由时钟树决定」这个机制。x1(0.18.4 量):理想树时泄漏 0 → 261.9 fs、残余 299.9 → 398.2 fs(+33 %);bundled 的 30 ps 树已在 fs/2 附近
  把共模泄漏翻到 223.4 fs(发端带内 227.2 fs),ρ = 0 也只到 254.5 fs、残余 365.5 → 385.3 fs(+5 %)。错的不是一个固定倍数,而是哪个设计杠杆管用 ——
  0.13 的判定就翻在树上(`forwarded-clock.md`)。**更正(第七次体检)**:此前这里写「会把 186 fs 全算进预算,错一个数量级」,在 bundled 链路上不成立。
- 怎么守:`tests/test_forwarded_clock.py` —— 相关 = 1 残余恰为 0(闭式与合成都为 0);跟踪带宽 ∞ → 0;无跟踪 → 两路独立功率和;
  闭式与合成 5% 内。`tests/test_local_pll.py`(里程碑 2)—— 本地 PLL 环路带宽 ∞ → 残余 0(本地噪声全压掉),→ 0 → 发端 + 本地
  两路功率和;没有环路带宽的本地 PLL 被 schema 拒绝。`tests/test_invariants.py::test_law2_*` 静态保证配置里除 `clocking.local_pll_*`
  外没有任何收端时钟字段、`clock/forwarded.py` 之外没有第二处合成相噪。

## 3 统计引擎是主引擎

- 为什么:1e-27 = 1e27 个 bit 里 1 个错;时域永远到不了。统计引擎用电压网格上精确的 ISI 分布 + log 域解析高斯尾
  (`log_ndtr`),不走 FFT 卷积(FFT 卷积在峰值 1e-16 以下没有精度),也不走线性域 `erfc`(1e-308 以下下溢成 0.0,
  段 0 体检发现它让最差 lane 永远是 lane 0)。
- 怎么守:`tests/test_engines.py` 三个 ~1e-4 工作点(噪声主导、抖动主导、混合)加一个 1e-6 点(2.5e7 符号)时域 / 统计在 0.5–2× 内;
  `tests/test_engines_deep.py`(`slow`,每周 `examples-full.yml` 的 `deep` 作业)跑 1e9 符号的 3e-8 点;`run_link` 默认只跑统计。
  段 9b 加一个低噪声 ISI 支撑点(10 µV 噪声、1e-6,3 % 内)。**这条铁律守不住模型本身**:两个引擎共用一个脉冲,非因果走线在每个点上都一致
  (第二次体检);脉冲的结构性质另有测试(`test_analytic_line_is_causal`、`test_touchstone_band_is_extended_past_the_file`)。
- 边界:2× 判据只对 LTI + 高斯成立;串扰(M2 起)按独立 ±1 干扰项进入,仍在该范围内;驱动器非线性不在模型里。
  诚实的尺度(段 4):波形路径每 1e6 符号约 6 s,1e-8 的 25 个误码要 2.5e9 符号 ≈ 5 h,只能手动触发;"1e-9" 在这个引擎上不可达。
  `sim.time_mode: samples` 只算采样值(逐光标内插求和),与波形路径同一算术,但有损走线的脉冲尾在 130 UI 内都高于主光标的 1e-6,
  光标数不减,因此并不更快;它只在短记忆信道(先进封装 2 mm,floor 1e-4 时 47 个光标,快 4×)上有意义。

## 4 多 lane 从第一天就在

- 怎么守:`tests/test_lanes.py` —— `lane_map` 三种修复模式;`lanes.count = 1` 的结果与 x4 模块的 lane 0 逐位相同;无跟踪器时
  残余 skew 把 lane 推离眼中心、最差 lane 按裕度取到它;有跟踪器时残余 skew 为 0、两 lane 相同;两个 bundled 配置(x16 降宽、
  x64 备用 lane)跑通。
- 里程碑 2:lane 间 FEXT 串扰(`channel.xtalk`)按**物理**邻接取邻 lane,死 lane 与闲置备用 lane 静默,修复后的重映射改变邻接
  (`tests/test_xtalk.py`);单 lane 的结果不受串扰设置影响。

## 5 规范数字只用原文

- 怎么守:`src/d2d_link/vendor/spec_sources/data/ucie.yaml`(spec_sources 的共享表,vendored + pin,0.16.0;此前是本库自己的 `data/spec/ucie_survey.yaml`)每条带 `source`;`tests/test_spec_sources.py` 核对 `grep "source: survey"` 的行数等于
  未核实条目数(0.16.1 起 1 条),`source: spec` 必须带 `quote`,引擎代码里没有 1e-27 / 25.0 / 0.75 字面量。
- 边界:综述来源本身的可靠性不在测试范围 —— 见 `spec-sources.md` 的逐条备注。
- 延伸(段 2):规范不管、仿真又必须有的数(走线 R / tanδ / Z0、叠层 w / h / ε_r、行为级串扰电平)是**模型估计**,在
  `src/d2d_link/data/spec/model_presets.yaml` 里每条 `source: model` + cite + note;`grep -c "source: model"` = 32(0.13.11 起含时钟路径抖动五项 × 两种封装;0.20.0 起含接收前端带宽 × 两种封装(0.20.1 起键名 `rx_bw_hz`、绝对值 32 GHz,此前是 `rx_bw_over_nyquist` = 2.0),此前是 30 条)。L、C 不在表里,由 Z0 与
  Hammerstad ε_eff 推出,信道延时与串扰估计共用一个介电常数。`tools/budget_report.py --sensitivity` 把每条 ±20%(dB 值 ±3 dB)看结论翻不翻 ——
  "哪些猜测决定结论"不再靠记忆。

## 6 数值指纹

- 怎么守:`tools/fingerprint.py record / compare`(Halo 方法);`tests/test_fingerprint.py` 保证 compare 能抓到任何一处变化、
  引擎两次运行逐位相同。重构 PR 必须附 compare 输出。0.18.2 起指纹也记判定:每 lane 的 passes、margin、target_ber、各目标的
  (值, 出处),每条链路的 passes、最差 lane、裕度与各目标的表 key —— 此前改一个目标或判定规则,判定翻了指纹仍逐位相同(第七次体检)。
- CI 里怎么守(`.github/workflows/ci.yml` 的 fingerprint job + `tools/fingerprint_walk.py`):同一台 runner 上记 base 与 head 两份指纹比较。
  base 由 `tools/fingerprint_base.py` 选,必须是 head 的祖先:PR 用它的 base;push 用上一个 head(0.19.8 起:上一个**被判过**的 head —— 向 GitHub 问那个提交上有没有 fingerprint 的结论,没有就沿第一父链往回找,中间的提交并进本次范围);force-push 后,main 上取新旧 head 的 merge base,
  其他分支从与 main 的 merge base 重新判整条分支;新分支首推用与 main 的 merge base。main 以外的分支不为已经在 `origin/main` 上的提交负责(`--exclude`)。
  动了数时逐提交裁定(0.19.3):范围是 base..head 的**每个提交,合并提交也算**;带标记的不判、也不录指纹;
  不带标记的普通提交与**它自己的父提交**比;不带标记的合并提交(PR 上 GitHub 的合成合并也是)与**两个父提交指纹的三方合并**比 ——
  两边都没动的值必须不变,只有一边动的值必须取那一边的;合并自己带来的值、丢掉一边的改动、两边对同一个值改得不一样,都算合并动了数。
  动了数却不带标记的提交被点名、job 红;要判的提交超过 `--max-walk`(12)也红。同一棵树的提交共用一次录制(PR 的 head 与跟得上 main 的合成合并不重录)。
  标记只认提交**标题**里的 `(numbers-move` 后接 `)`、`:`、`,`,没有别的放行方式(PR 标签 0.19.3 起不读)。标题 = 提交说明的**第一行**(不是 git 的 `%s`,那是第一段),
  合并提交默认标题里的分支名不算(`Merge branch 'x'`、`Merge pull request #N from o/x` 里的 x;0.19.8)。有两个合并基的交叉合并先把两个基的指纹合并成一个虚拟基再比(git 的 recursive 策略同样做法;0.19.8)。
  更正:本条此前写「合并提交本身不判」「PR 也可以加标签」「force-push 时按 SHA 取回旧 head 作 base」,第八次体检查出这三处各是一个洞,0.19.3 改掉。
  不判的一种:两端指纹逐位相同的范围不走查,所以功能分支合并 main 时把 main 动的数丢掉,在该分支自己的 push 运行上是绿的;以 main 为 base 的 PR 运行与 main 的 push 运行会红。
- 边界:main 没有分支保护时,红的 PR 照样能合并、也能绕过 PR 直接推 —— 那次推送自己的 push 检查仍会判,但挡不住(ROADMAP P2 #4)。
  更正(0.19.8):「仍会判」不总成立 —— 头提交信息带 `[skip ci]` 的推送 GitHub 根本不启动工作流。现在下一次推送会把它并进来判(见上);问不到 GitHub 时退回旧行为并打 warning。
  更正(0.20.3):「判过」= 本分支的 push 运行里 fingerprint job 的比对步骤跑到了(绿或红);同一提交上别的运行、还在跑的、比对之前就挂的都不算。
  问不到 GitHub 时不再退回旧行为:main 上报错,分支上从与 main 的合并基准整支重判。squash 合并会丢掉提交标题里的标记,合并用 merge commit(ROADMAP P2 #4)。
