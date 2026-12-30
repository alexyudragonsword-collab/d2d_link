---
type: project_topic
status: active
summary: "统计引擎(主)与时域引擎(校核)各自怎么算、为什么能到 1e-27、2× 判据在哪些点上量过。"
tags: [statistical, time-domain, ber]
contains: [decision, lesson]
created: "2026-10-12"
updated: "2026-11-02"
related: [architecture-invariants.md, forwarded-clock.md]
authoring_mode: ai_generated
---
# 双引擎

## 当前结论

**统计引擎**(`engine/statistical.py`)在 LTI + 高斯下精确:

- 采样值 = 主光标 + Σ c_k b_k + 噪声。ISI 分布在电压网格(`sim.stat_isi_bin_v`,默认 50 µV)上**精确**地逐光标移位相加:
  每个光标(本 lane 的与邻 lane 串扰的同等对待)把分布分成两份半权重、各移 ±c_k,分数移位按线性内插分到相邻两格(均值精确,
  方差每光标最多多 f(1−f)·bin²)。一个光标也不丢、不并方差。唯一近似是 bin,bin 减半就是收敛检验(段 1):x5 耦合中间 lane
  349 个光标,bin 100/50/20/10 µV → 眼宽 0.6844/0.6848/0.68488/0.68490 UI,眼高 138.5/138.8/138.83/138.84 mV。
  旧的"枚举最大 12 个 + 高斯余项"在同一点给 0.671 UI / 137.5 mV 且随 M 不收敛(8/12/16 → 0.613/0.671/0.683)—— 悲观 0.014 UI。
- 误码率 = 分布各格 × 高斯尾,在 **log 域**求和(`log_ndtr` + logsumexp 的 numpy 实现;scipy 的 `logsumexp` 每次调用开销 0.5 ms,
  被调用两万次时占一半运行时间)。`StatResult.log10_ber` 是原始量,`ber = 10**log10_ber`(低于 1e-308 为 0.0,排名只看 log10)。
  不用 FFT 卷积 PDF —— 那在峰值 1e-16 以下没有精度,到不了 1e-27;也不用线性域 `erfc` —— 1e-27 链路每个 lane 自家眼中心的 BER
  都在 10^-400 量级,`erfc` 下溢成恰好 0.0,最差 lane 永远是 lane 0(段 0 体检的头号问题)。
- 决策阈值处的尾对每个 ISI 模型只算一次并缓存(浴盆相邻相位的抖动偏移落在同一细网格上):x1 一个 lane 2.8 s(旧枚举 3–4 s);
  段 3 的眼边求根落在细网格之外(模型不命中缓存),每 lane 多约 1.8 s → 4.6 s;性能轮(0.10.0)先在细网格上二分到一格再做一步 Illinois,x1 回到 2.5 s(见下)。
- 采样抖动在相位轴上做:残余的高斯部分 σ_j(`ForwardedClock.budget().gaussian_s`,闭式)作高斯核,BER(φ) = Σ_j w_j BER0(φ + δ_j),
  δ 均匀网格、步长 ≤ σ/4 且是浴盆网格的整数细分(不细于 base/256)、范围 ±12σ(+2 个保护节点);PI 量化是矩形核、剖面杂散是反正弦核
  (段 3,远小于 σ 的并入方差),三者卷积。DDR 占空比误差(收端 `dcd_ui` + 有本地 PLL 时的发端 `tx_dcd_ui`)是两个相位平均。
  深处(1e-100 以下)的浴盆数值由核最外的节点决定,不是物理量;眼宽边界的 1e-27 处不受影响(段 3 已验证)。
- 采样相位:目标 BER 处最宽开眼区的中点(眼居中跟踪器);配置可固定。眼高用同一套尾和二分求。眼宽的两条边(段 3 起)在**真实浴盆上**
  用安全的 regula falsi(Illinois)求 BER = 目标的相位,不再在两个网格点之间按 log BER 内插(性能轮起:先在抖动核的细网格上二分到一格 ——这些相位的模型浴盆已经建过,只花尾的钱 —— 再做一步离网格的 Illinois,末了在几个 1e-3 UI 宽的括号里按 log 线性取边;x1 与 24 步求根的边同到 1e-7 UI,0 步离网格差 4e-6;无抖动时细网格就是浴盆网格、一格里能藏几百个数量级的悬崖,这时(网格步 > base/4)仍跑到 1e-5 UI 的完整 Illinois —— 第一版没分这个情形,2 mm 无极点线的眼宽又回到 1.026 UI,测试抓住):
  眼边外侧的网格点可能低一百个数量级、由抖动核最外的节点决定,内插出的边随网格密度与核的范围漂 2e-3 UI(16 点网格)。
  现在 16 与 128 点网格的眼宽相同到 1e-5(x1 0.77408 UI,0.11 的数;0.12 是 0.7614)。窗口 ±0.5 UI,开眼区触边时向该侧再扩 0.5(M3);
  BER 对相位**不**周期(偏 1 UI 采到邻符号,0.5)。
- 脉冲窗与光标(段 9b):脉冲的时间窗是 2(n_freq − 1)/osr UI(`channel.n_freq` 默认 8192 → 512 UI;0.11 的 2048 给 128 UI,窗末尾还有主光标的 3.5e-3);
  统计引擎每侧读 `sim.stat_cursor_reach`(256)个光标,两端低于峰值 `sim.stat_cursor_floor`(1e-6)的丢掉 —— 旧的写死 64 丢了 +64 UI 后的 62 个光标而时域不丢。
  8192 → 16384 眼宽变 < 2e-4 UI。x1 每 lane 2.5 → 2.6 s;x16 模块 29 → 50 s(光标 204 → 421;门限 1e-9 时 1304 个、84 s);性能轮 II 收回到 1.3 / 19.3 s。
- 相位参考(段 1):`LinkResponse.main_index` 是脉冲**半幅宽的中点**,不再是峰值样本 —— 峰值在平顶脉冲上三次把窗口带偏
  (M1 左缘、M1 argmin、M3 末端)。bundled 配置的 `phase_ui` 因此整体平移(x1:−0.0198 → 见 LOG),眼高 / 眼宽不变。
- 眼宽**硬上限 1 UI**:一个符号的眼不可能比符号宽,读出 > 1 的是无发端极点的短线在带边的 Gibbs 振铃(0–1 mm 无 `tx.bw_hz` 时
  原始读数 1.026 UI)。截断后 `extras["eye_width_clipped"] = True`、原值在 `eye_width_raw_ui`、`summary()` 打 "(clipped)"。

**时域引擎**(`engine/timedomain.py`)不近似统计引擎假设的任何东西:同一脉冲(fftconvolve)、同一噪声(采样点上加)、
同一抖动谱(`ForwardedClock.synthesize` 的逐符号残余);分块含过去 n_tail 与未来 n_pre 符号。PRBS 按 t 位一步向量化。
段 4:超过 2^24 符号时抖动按块流式合成(`synthesize_blocks`),2.5e9 符号不再需要 20 GB;`sim.time_mode: samples` 只算采样值
(每符号的光标按它自己的采样瞬间线性内插后与符号序列点乘,与波形路径的 `np.interp` 同一算术,误码逐个相同、样本差 1e-12 V),
唯一近似是 `time_cursor_floor`(默认 1e-6 × 主光标)—— 但 25 mm 有损线的脉冲尾在 130 UI 内都高于它,光标一个不少,所以**不比 FFT 波形快**
(1e6 符号 9 s 对 6 s);只在短记忆信道上(先进 2 mm、floor 1e-4:47 个光标,1.5 s 对 5.9 s)有意义。结论:FFT 波形路径在 numpy 里已接近最优,
"快 10–50×"的预期不成立。

## 2× 判据量到的点(25 mm、32 GT/s、`tests/test_engines.py`)

段 9b 加了一个**低噪声 ISI 支撑点**(`test_isi_support_agrees_at_low_noise`):10 µV 噪声、无抖动、目标 1e-6,统计引擎的精确 ISI 分布尾对
时域 `samples` 模式 1e6 符号的采样眼 —— 269.1 对 ~272 mV(1.1 %),判据 3 %。它看得见一个引擎丢光标另一个不丢;看不见两个引擎共用的脉冲本身的错
(非因果走线在所有一致性测试里活了下来:铁律 3 的 2× 点带 45–50 mV 噪声,10 mV 级的 ISI 差淹没在噪声里)。

| 工作点 | 统计 BER | 时域 BER(误码数) | 比 |
|---|---|---|---|
| 噪声主导,50 mV | 7.09e-4 | 6.48e-4(259 / 4e5) | 0.91 |
| 抖动主导,两路 3 ps、无跟踪 | 1.17e-4 | 1.00e-4(100 / 1e6) | 0.85 |
| 混合:噪声 45 mV + 两路 2 ps、无跟踪 | — | ≥ 25 误码 | 0.5–2× 内(`test_mixed_noise_and_jitter_within_2x`;早期 40 mV 的 9 误码点 0.54 已换掉) |

示例 03(2e7 符号,0.13.0):噪声主导 1e-6 处 1.50(30 误码)、抖动主导 1e-6 处 1.12(16 误码)、混合 1e-5 处 0.90(18 误码 / 2e6)。段 9b 起两引擎都钉在调噪声的那个相位上(`rx.sampling_phase_ui`):让统计引擎在加大的噪声下重新居中,关着的眼会把采样点挪到脉冲最高处(+0.23 UI),BER 比调定点低 3×、只剩 12 个误码。

## 深一致性(段 4)

| 点 | 符号数 | 用时(本机) | 在哪 |
|---|---|---|---|
| 1e-6,噪声主导 25 mm | 2.5e7 | ~3 min | `tests/test_engines.py::test_one_in_a_million_point_within_2x`(套件) |
| 3e-8,同一链路 | 1e9 | ~1.75 h | `tests/test_engines_deep.py`(`pytest -m slow`;每周 `examples-full.yml` 的 `deep`) |
| 1e-8(25 误码) | 2.5e9 | ~5 h | 同一测试,`D2D_DEEP_SYMBOLS=2500000000 D2D_DEEP_BER=1e-8`,手动 |

统计引擎(段 4 的逐位不变优化):`_shift_add` 对 |c| < bin 的光标合并两次加法(a + a 精确)、尾的标量路径不再 reshape、
`_logsumexp` 一维快路径、模型缓存上限 5 万;`run_link` 对邻接与残余 skew 相同的 lane 复用结果(x16 内侧 6 个 lane 一次算完)。
x1 每 lane 4.6 → 4.2 s;指纹 2698 项逐位相同(`fp_p3` → `fp_p4a`)。

## 性能轮(0.10.0,数字会变的那次)

三处改动,x1 每 lane 4.2 → 2.5 s(空闲机器 1.6 s),x5 耦合模块 80 → 40 s(空闲 21 s),x16 模块 64 s(空闲 29 s;性能轮的数是三个任务并行时量的):

- **眼边求根贴细网格**(上文):每 lane 省 ~1.8 s;边对旧算法 1e-7 UI 内。
- **`half_eye` 用 Illinois 代替 60 步二分**:高斯尾在 log 域对 h 是二次的,所以 g(h) = √(−log₁₀ tail) 近似线性,在 g 上做安全的 regula falsi,
  约 6 次求值到 0.1 µV(旧二分 60 次、停在范围的 2⁻⁶⁰);ISI 让 g 略弯,安全机制吃掉。眼高只在 1e-7 V 量级变。
- **亚 bin 光标合成一个核**:|c| < bin 的光标是 3 抽头核 [f/2, 1−f, f/2],这些核可交换,整条小光标尾合成一个核(小数组上建)再与分布卷一次;
  x1 的 130 个光标里约 45 % 走这条路,`_shift_add` 调用 59.9k → 33.3k。求和顺序变了,分布末位变。
- 不做的:攻击 lane 的 PRBS 按物理编号播种**不是缺陷** —— 每个 lane 的运行是独立仿真,攻击 lane 的数据流是那条物理 lane 的属性,
  受害 lane 按逻辑编号播种与它不冲突(盐不同,流永不相同)。方案里那一条删掉。
- 还在的热点(每 lane 2.5 s 里):`_shift_add` 0.65 s、`log10_tail` 0.6 s(3230 次,每次一个模型全部 bin 的 log_ndtr)、模型建造 0.17 s。
  再往下要把尾按模型批量算(各模型网格不同,需按段 logsumexp),收益 ~0.5 s,留着。

## 性能轮 II(0.12.2,末位会变的那次)

- 9b 的 512 UI 窗把模块 lane 的光标数翻倍(x16 584 个,其中 ~480 个低于一个 bin),x16 模块 29 → 50 s。剖析:`isi_model` 41 s 里 4.4 M 次 `np.convolve`(每个亚 bin 光标卷一次 3 抽头核)25 s。
- `small_kernel`:16 个光标一块,块内的核在二维数组上逐步建(每步三个切片乘、两个加),块核再相卷;480 光标 1.12 → 0.48 ms。先把所有相位的核在一个二维数组上一起建(1000 × 1000 × 480 步)反而更慢:
  链的乘加量 ~n² 与调用开销同量级,大临时数组的内存流量更贵。
- `_assemble` 先核后链:大光标的移位相加从核出发,省掉 2400 bin × 960 抽头的最后一次卷积(每模型 2.3 M 乘加)。
- 两处都是同一组因子换结合顺序:`np.convolve` 的 3 项点积走 BLAS(可能 FMA),切片公式复现不了它的末位 —— 指纹 3100 项 134 变、最大相对差 6.5e-14(`ber`),眼 ≤ 2e-16。
- 空闲机器:x1 1.3 s、x5 耦合 13.6 s、x16 19.3 s、x64 0.8 s。
- 轮 III(0.12.5):分块核跨相位成批(`prefetch` / `isi_models`,行 = 所有相位的所有块、33 列 —— 轮 II 否掉的"跨相位批量"只在宽数组上不划算)、
  `read_cursors` 直接索引 + 峰值缓存、`_shift_add` 少一次加;cProfile x16 28.0 → 23.8 s,指纹逐位相同。numpy 层面到此为止。

## 里程碑 2 的点(`tests/test_engines_m2.py`、`tests/test_xtalk.py`、示例 06;数字是 0.12.0 的)

| 工作点 | 比 | 备注 |
|---|---|---|
| 本地 PLL 有色时钟噪声(两剖面 +30 dB,噪声调到 1e-5) | 0.80(32 / 4e6) | 抖动 3.0 ps = 0.097 UI;段 3 前 0.92(36),杂散相位抽样改变了随机流 |
| 量化(1/32 UI)+ 4 UI 延迟跟踪器 | 0.98(39 / 4e6) | 量化在统计里是矩形核卷积 |
| x3 模块 −14 dB 串扰,中间 lane | 0.83(27 / 2e6),边 lane 0.94 / 1.05 | 串扰光标与 ISI 同等进入分布(段 1 前是同等枚举) |
| 先进封装 2 mm + CTLE 3 dB + 0.06 UI DCD | 0.77(31 / 4e6) | |
| 漫游 2.5 ps/路径、3 MHz 角、2 MHz 跟踪 + 噪声 38 mV | 0.78(31 / 4e6,30 簇) | 第一次纯漫游 5 ps 的点 0.30(113 误码只有几簇):不是引擎不一致,慢漫游让采样点一次偏出几千符号,簇数才是样本量 |

## 决策记录

- 最差 lane(段 1):按**相对裕度最小**取 —— `min(眼高裕度/目标, 眼宽裕度/目标)`,`StatResult.margin`;并列取编号小的。
  `LinkResult.log10_ber_worst` 按 log10 取最大。不能按 BER 排:见上。`consistency_ratios` 用 log10 差计算,统计 BER 不可达时才给 inf。
- 静态 skew 与跟踪器的口径(段 1):有每 lane 跟踪器(`track_bw_hz > 0`)时静态偏差是环路的直流,被完整跟掉,残余 skew = 0,
  只剩 PI 量化(已作均匀抖动项);无跟踪器时一次性 deskew 留下 skew 模步长。之前两者同时计入(双算)。
  `standard_32g_x16_module`(2 MHz 跟踪器、1/64 PI)因此每个 lane 的残余 skew 归零 —— 见 LOG 的数字。
- 时域引擎的分块填充(段 1):`n_tail` / `n_pre` 按实际采样相位 + skew + DCD + |抖动|max 加余量;采样点越界时 **assert**
  而不是让 `np.interp` 静默钳位(旧代码越界只多 1 个符号的余量,窗口扩到 ±1 UI 的眼可能踩到)。

- 眼高定义:上下两个半眼各自在目标 BER 处的边界之和(`vref_offset_v` ≠ 0 时不对称)。
- 噪声默认加在采样点(每符号一个高斯样本),两边口径一致;段 7 起 `rx.noise_at: input` 把它放到前端输入,统计引擎按 ∫|H_fe H_ctle|² df / f_N 折算到采样器,时域波形路径真的滤(见 `cairn/receiver.md`)。
- 串扰(M2):攻击 lane 的符号与受害 lane 独立,所以串扰光标在统计里就是额外的 ±1 干扰项;时域给每个攻击 lane 独立 PRBS、
  脉冲按相对 skew 做分数延迟(线性内插,与统计读光标的方式一致)。
- 时域的 Poisson 置信区间以误码独立为前提;`error_bursts` 远小于 `n_errors` 时区间无效。

## 教训

- 两个引擎的一致不证明模型对:它们共用 `link_response` 的脉冲,非因果走线(段 9b)在每个 2× 点上都"一致"。模型要靠结构性质的测试(因果、守恒)。
- `StatResult.sigma_jitter_s` 是高斯预算;PI 量化的矩形核在求积里一直算着,但 summary 没写 —— `sigma_sampling_s`(功率和)自段 9b 起打印"(+ PI step: … fs at the sampler)"。
- Gauss–Hermite 节点在抖动主导时偏 2.19×,见 `engineering-pitfalls.md`。
- 时域分块越界,见同文件。

## lane 并行(0.18.6)

- `sim.workers` > 1(0 = 每核一个)时 `run_link` 把模块里**不同**的 lane(去重后的 key)交给进程池;每个 lane 的统计运行自成一体、确定性,
  结果逐位等于顺序跑(`tests/test_lanes.py::test_parallel_lanes_are_bit_identical`)。`tools/fingerprint.py` 用 `workers=0` 记。
  更正(0.19.4):这里原来写「CI 的 base(旧工具顺序记)对 head(并行记)每次推送都在核这条承诺」—— 只在 0.18.6 那一次成立,此后 base 与 head 都并行记,指纹不再核它。
  守它的是 `test_parallel_lanes_are_bit_identical` 的两个用例:3 lane 带 skew,以及 4 + 1 备用、坏一条、带 FEXT / NEXT 与反向 lane 相位的模块(0.19.4 加)。4 核:x16 模块 11.9 → 3.6 s,x5 8.2 → 3.1 s,指纹记录 45 → 27 s。
- **坑:进程的启动方式**:forkserver / spawn 会在每个 worker 里重新导入调用方的 `__main__` —— 没有 `if __name__ == "__main__"` 的示例脚本会每个 worker 再跑一遍,
  从 stdin 喂的代码直接起不来(0.18.6 试过 forkserver 后撤回)。所以显式用 fork(Python 3.14 起默认是 forkserver);fork 一个多线程进程会出 DeprecationWarning,lane worker 不持锁。
  Windows 只能 spawn,那里调用方要加 `__main__` 守卫。
  contains: pitfall
- 0.18.6 的剖面(cProfile,x16 模块 14.4 s):`_shift_add` 3.5 s(39.6 万次,每次约 9 µs)、块核 `small_kernels` + `np.convolve` 约 3.3 s、`log10_tail` 2.0 s(scipy `log_ndtr`);预分配双缓冲的原型 0.07 对 0.07 s / 400 条链。默认仍是 1 个 worker:示例与 GUI 的任务本身已并行。时域波形路径每 1e6 符号约 6 s;`samples` 模式在有损线上不更快(脉冲尾 130 UI 内都 > 1e-6 主光标)。
- 单 lane 内没再提速:`_shift_add` 链每步至少六个 numpy 运算,预分配双缓冲逐位相同但不更快;改求和结合顺序会动数(铁律 6),不做。
