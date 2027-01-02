# 更新日志 / Changelog

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/),按里程碑而非逐条提交组织。

---

## [0.20.3] — 2027-01-02 — 第十次体检 C 组:CI 指纹守卫怎样才算「判过」

只改工具、测试和 CI 配置;指纹 4830 个值逐位不变。日常的「PR + 合并提交」路径此前就没问题,下面每个洞都要特定的操作序列才触发。

- **结论 = 本分支的 push 运行,且比对那一步跑到了**(`tools/fingerprint_base.py::verdict_from_github`)。0.19.8 问的是「这个提交上有没有叫 `fingerprint` 的 check run」,
  于是这些都被当成 main 的结论:手动触发的运行(只比 HEAD 与第一父提交)、另一个分支指到同一提交的运行(范围是空的;真实仓库里 4e7abb4、6789810、0cbd4e9
  各挂两个分支的运行)、还在跑而后来被取消的运行、装包就挂掉的 job。复现过的序列:两次没起工作流的合并 + 一次手动触发,下一次推送全绿,第一个合并里未标记的动数没人判。
  现在问 `actions/workflows/ci.yml/runs?head_sha=…&event=push&branch=<本分支>`,再看该运行 `fingerprint` job 的 `Compare` 步骤是否结束为 success / failure
  (job 权限 `checks: read` → `actions: read`)。比对步骤的红仍算结论:那段范围判过了,红留在那个提交上 —— 否则 main 上一次未标记的动数会让之后每次推送都红。
  还在跑的运行不算:基准往回退到最近一个判过的提交,提示里写明「等它跑完后重跑本 job 可以缩小范围」。
- **退路改为不放行**。「问不到 GitHub」「往回 50 个提交都没判过」此前警告后拿上一个头当基准(后一种工具已经知道它没被判),测试还把这两条钉成了预期。
  现在 main 上是错误(重跑即可),分支上从与 main 的合并基准重新判整个分支。强推 main 后取的合并基准、main 没有 `before` 时取的第一父提交,也和别的基准一样先问判没判过。
- **报错的用例让录制失败**(`tools/fingerprint.py record --fail-on-skip`):带 PLL profile 的链路两边都抛异常时录到 206 个值(应为 4830),
  此前退出 0、比对「bit-identical」;诱因是依赖升级(`pyproject` 只有下界)。今天的指纹里没有报错的条目。
- **手写的合并标题不再丢标记**(`fingerprint_walk.subject_of`):0.19.8 把以 Merge 开头的标题里所有引号之间的内容、from / of / into 后面的词全去掉,
  「Merge the PLL's retune (numbers-move: x5's lanes)」的标记夹在两个撇号之间被剥掉(误红)。现在只从头去掉默认标题自己的词(`branch 'x'`、`of <url>`、`into <分支>`、
  `pull request #N from <分支>`),后面的文字原样保留;分支名里带标记的默认标题仍然不算。
- 父提交没有合并基、或有三个以上时,合并不带标记就红(每一侧都算改过所有值):此前只写在 docstring 里,现在报错信息写明。`Revert "…(numbers-move…)"` 与 `fixup!` 继承标记,写进了文档。
- 测试(`tests/test_fingerprint.py`,+5 条):`verdict_from_github` 此前没有任何测试,现在对着一个无视所有查询条件的假 GitHub 测;体检的序列在临时仓库里重放;
  CLI 把被推送的分支交给查询;`ci.yml` 的 job 名、步骤名、`--slug`、token、权限、`--fail-on-skip`(去掉任何一个此前都照样绿)。
  对工具和 `ci.yml` 的 22 种故意改坏各有测试失败;旧工具在其中 8 条测试上失败。
- `tests/test_vendor_check.py` 找姊妹库用的是一台机器上的两个绝对路径,其中一个把 `Halo_Serdes` 写成小写,本地两条测试一直静默跳过;现在按库名在上级目录下找(7 过、0 跳过)。
- **没有用代码解决**:squash 合并用 PR 标题当提交标题,PR 里带标记的提交不在了,PR 绿、main 红且无从补标记。仓库现在允许 squash;这是仓库设置,记在 ROADMAP P2 #4(与分支保护同一处)。
- ROADMAP:P2 #9 做完已删;留下的记在 P2 #4(squash)与 P3 #11(比对步骤里崩掉的红也算结论)。

## [0.20.2] — 2027-01-02 — 第十次体检 B 组:reach 更正与文档

- **模型 reach 是 44 mm(1.76×),不是 40 mm(1.60×)**。0.20.0 报的「50 → 40 mm,2.00× → 1.60×,平坦前端值 10 mm」读的是示例 02 与测试的 5 mm 档位。按 1 mm:
  32 GHz 前端 44 mm 过(0.6517 UI)、45 mm 不过(0.6447);平坦前端 51 mm 过(0.6533)、52 mm 不过(0.6458),即 **51 → 44 mm、2.04× → 1.76×、7 mm**。
  此前的「刚好 2.00×、压在判据边上」也是档位造成的:平坦前端的链路略超出 2× 的带。判定与其余结论不变。
  - `tests/test_engines.py::test_reach_is_within_2x_of_the_survey` 按 1 mm 扫,断言 44 / 45 与平坦 51 / 52、眼宽 0.6517 / 0.6447,比值由找到的长度算
    (此前的 `40.0 / reach == 1.6` 在综述给 25 mm 后是常数,什么引擎都过)。
  - 示例 02 在 5 mm 表夹出的区间里按 1 mm 细扫(41–44 mm 四行),报 44 mm、1.76×;期望输出重录。
  - README、`cairn/receiver.md`、`cairn/engineering-pitfalls.md` 改数并留更正说明;0.20.0 条目加了指向这里的一句。
- **文档小毛病**(0.20.0 的数字改写逐行核过是干净的,这些不改结论):
  - `cairn/spec-sources.md` 预设「30 条」→ 32;x5「只差 0.010 UI」→ 眼宽差 0.007 UI(相对裕度 −0.010)。「差 0.010 / 0.087」是相对裕度、「差 0.007 / 0.057 UI」是眼宽差,
    此前两种都叫「差」;0.20.0 条目的表头写明是相对裕度。
  - `cairn/receiver.md`:x5 训练 BER 的代价各 lane 0.0057 / 0.0051 / 0.0115 / 0.0036 / 0.0007 UI(此前写「0.004–0.012」,漏了 lane 4;0.012 是舍入后相减),
    驻留 0.0024 / 0.0030 / 0.0030 / 0.0030 / 0.0024 UI —— 「驻留比训练 BER 的代价小」在 lane 4 不成立、lane 3 接近持平,改为「同量级」。
  - `cairn/crosstalk.md`:FEXT 脉冲的时间是相对参考采样点(`main_index`)量的,不是「受害 lane 峰值」;脉冲最大值晚 0.31 / 0.28 / 0.22 / 0.125 UI
    (平坦 / 64 / 32 / 16 GHz),「0.594 UI」在 16 GHz 是 0.656。数字与结论不变。
  - `cairn/receiver.md` 对已删的 P2 #2 的引用、ROADMAP P3 #5 引的 README 原文、P3 #6 的「六篇 `updated:`」(现只剩 `gui.md`)。
- 示例 09:「CTLE at 35 mm (the table reach x 1.4 of example 02)」→「(1.4 x the table reach of 25 mm)」(35 mm 早已不是示例 02 的 reach);删掉 0.20.0 起的空操作
  `with_rx(reach, bw_hz=32e9)`。期望输出重录,只动这一行。
- `tests/test_timedomain.py` 的四处 `np.allclose(…, atol=1e-9)` 加 `rtol=0.0`:numpy 默认的 `rtol=1e-5` 让 0.2 V 的样本上容差约 2 µV,不是注释说的 1 nV。四处都过。
- 有意不改:示例 03 的三个一致性点只数到 31 / 17 / 16 个误码(它自己打印 95 % 区间);判据在套件里(≥ 40 误码,`tests/test_engines.py`、`tests/test_front_end.py`),记在 `cairn/engines.md`。
- ROADMAP:P1 #5、P3 #8 做完已删。指纹 4830 个值逐位不变。

## [0.20.1] — 2027-01-02 — 第十次体检 A 组:前端路径的测试(指纹加用例)

第十次体检(只读复查 0.19.7–0.20.0,三路独立审查)没有发现代码 bug,两个引擎在带前端极点的链路上一致;问题在覆盖:0.20.0 给 bundled 配置加了 32 GHz 前端,
而套件里的一致性测试、结构性探针和指纹的合成用例用的都还是默认的平坦前端。A 组修完,B、C、D 组记入 ROADMAP(P1 #5、P3 #8;P2 #9;P3 #9;另有 P3 #10)。

- **新 `tests/test_front_end.py`(12 条)**:
  - 铁律 3 带着 bundled 前端:x1(噪声 45 mV,54 误码,时域 / 统计 0.78)、耦合 x5 五条 lane(噪声 50 mV,每 lane 131–169 误码,0.86–1.08)、
    35 mm + 24 GHz + CTLE 4 dB(123 误码,0.87)。x5 此前从没过过时域引擎。
  - 时域引擎量到的采样点串扰对统计引擎的 `xtalk_rms_v`:x5 最差 lane 4.886 对 4.871 mV(1 % 内)。
  - 「极点乘在接收端看到的每个脉冲上」:直通、FEXT、NEXT、Touchstone 串扰、串 CTLE 五种情形,带极点的频谱 = 不带的 × 1/(1 + jf/bw),
    实测差 ≤ 5.5e-3(判据 2e-2;漏掉极点时差 0.35–0.42)。
  - 降速不动前端、标签不变;平坦行的设计侧真的重跑(+0.205 → +0.159);报告的 Receiver 一行(GUI 的那一行在 `tests/test_gui.py`,要 dash)。
- **堵住的变异**(各在完整仓库副本里跑,此前都过整个套件):NEXT / Touchstone 串扰不过前端、开 CTLE 丢极点、`with_data_rate` 缩放带宽、
  平坦行两侧都抄名义值(0.20.0 自己删了抓它的断言)、报告一律写 flat;另加三条:FEXT 不过前端、标签按倍数判、平坦行设计侧按倍数取。8 条现在都被抓住(另有「只有 Touchstone 串扰不过前端」一条,也红)。
- **预设改成绝对值**:`rx_bw_over_nyquist` = 2.0 → **`rx_bw_hz` = 32 GHz**(仍是 `source: model`,预设仍 32 条)。决定是「硬件,不随速率缩放」,按倍数登记时同一个 32 GHz
  在 16 GT/s 下读成 `config`,平坦配置那一行的设计侧在 4 GT/s 是 4 GHz。现在任何速率下等于预设都标 `model`(`report.front_end_estimate_hz`)。五个配置的数不变。
- **预设表里有一个值一直是字符串**:YAML 1.1 把 `2.0e3`(指数不带符号)读成字符串,先进封装的 `rdc_ohm_m` 在表里是 `'2.0e3'`;配置层经 schema 转成了数,所以模型没受影响(`cfg.rlgc()` 给 2000.0,指纹不动)。新预设写成 `32.0e9` 时同样被读成字符串,直接比较才暴露。两处改成带符号的指数,
  新增 `test_every_preset_value_is_a_number`。
- **报告写明前端是估计**:`budget_report` 与 GUI 的 Receiver 一行,bundled 带宽后加「(a model estimate, not a specification value)」;0.20.0 起这一行只写「32 GHz first-order」。
- **指纹加四个前端用例**(4484 → 4830 个值,新增 346、原有的一个没动):`front_end_ctle`(24 GHz + CTLE,两个引擎)、`front_end_input_noise`(20 GHz、噪声算在输入、
  时域引擎滤噪声)、`front_end_next`(NEXT + 极点)、`front_end_touchstone`。此前四种改法(噪声增益 ×2、噪声冲激不带极点、NEXT / Touchstone 不带极点、
  非 32 GHz 的极点减半)指纹逐位不变;现在各动 15 / 2 / 54 / 127 个值。录制留下的临时目录改为退出时清掉。
- **结构性探针每个配置测两遍**(`tests/test_structure.py`,30 → 60 条):bundled 前端与平坦前端各一套阈值。极点正好抹平这些探针要看的东西(网格顶端 0.081 → 0.0050),
  原阈值松了 9–33 倍,而平坦路径已经没人测。新阈值(bundled / 平坦):网格顶端 0.012 / 0.15,提前到达 5e-4 / 2e-3,串扰提前 6e-4 / 2e-3,窗尾 1.5e-4 / 4e-4,
  各在实测最差值的 1.9–2.5 倍。
- **被推翻的说法**(未改正文,见 ROADMAP P1 #5):0.20.0 报的「模型 reach 50 → 40 mm(2.00× → 1.60×)」是 5 mm 档位;按 1 mm 是 **51 → 44 mm(2.04× → 1.76×)**。

## [0.20.0] — 2027-01-01 — 接收前端带宽写进配置:32 GHz(动数)

ROADMAP P2 #2 做完已删。五个 bundled 配置此前都不写 `rx.bw_hz`,等于接收前端无限快 —— 每个「过」都靠这个理想化。
用户定:前端一阶极点 **32 GHz(2 × Nyquist)**,噪声 3 mV **留在采样点**。规范没有这个数,所以它是估计:`model_presets.yaml` 新增 `rx_bw_over_nyquist` = 2.0(`source: model`,每种封装一条,预设共 32 条),配置写同一个数,测试守着两边一致。

- **判定没有翻**,眼都变小(16 点网格,最差 lane 眼宽 / 相对裕度 (眼宽 − 0.65)/0.65;括号里是平坦前端时):
  x1 0.7534 / +0.159(0.7835 / +0.205)· x16 模块 0.7391 / +0.137(0.7637 / +0.175)· x16 repair 0.7206 / +0.109(0.7437 / +0.144)· x64 spare 0.7681 / +0.182(0.7766 / +0.195)· x5 0.5933 / **−0.087 不过**(0.6432 / −0.010)。
- **变了的结论**:
  - 模型 reach **50 mm → 40 mm**(示例 02:45 mm 0.645 UI、50 mm 0.607 UI 都不过);对规范表 25 mm 是 1.60×,不再「刚好 2.00×、压在判据边上」。平坦前端值 10 mm 的 reach。(**更正见 0.20.2**:这些是 5 mm 档位的数;按 1 mm 是 51 → 44 mm、2.04× → 1.76×、7 mm。)
  - x5 的不过不再是擦边:−0.010 → −0.087,lane 1、3 也不过了(指纹里两条 lane 的 passes 由 True 变 False);示例 13 里单独 ±20 % 就能把它救回来的估计从 8 项剩 1 项(介质厚度)。
  - x16 模块把串扰从预设 −30 dB 提到 −20 dB:0.661 UI 过 → 0.640 UI **不过**(示例 05)。
  - x5 关掉 PI 步长一项不再够(0.652 过 → 0.601 不过;只关串扰或只关抖动仍过)。x16 模块的最差 lane 由逻辑 2 变成 4。
  - 「连 0.75 UI 也过」:此前 x1、x16 模块、x64 都过,现在只有 x1(0.753,只多 0.003)和 x64(0.768);示例 10 的「x1 与 x16 模块每个点都过 0.75 UI」不再成立(x16 最差 0.739)。
  - x16 模块的抖动预算:σ* 586.0 → 542.6 fs,余量 483 → 429 fs(24 个组合仍全过);x16 repair 能承受的 PLL 电平 +6.8 → +5.8 dB。
  - x5 上「有限驻留的代价比训练 BER 小一个量级」不再成立:驻留 0.003 UI 对训练 BER 0.004–0.012 UI(`cairn/receiver.md` 有更正)。
  - 四个过的配置在示例 13 里仍然没有一项翻;最近的一侧都还是 0.70 UI 目标:x1 +0.076、x16 模块 +0.056、x16 repair **+0.029**、x64 +0.097(平坦前端时 +0.119 / +0.091 / +0.063 / +0.109)。
- 敏感性:前端现在是一行普通的 ±20 % 估计 `rx_bw_hz`(25.6 / 38.4 GHz,来源 model):x1 +0.138 / +0.171,x16 模块 +0.118 / +0.149,x16 repair +0.092 / +0.118,x64 +0.174 / +0.185,都不翻。
  配置写了别的带宽时来源是 config;不写时仍是原来单侧的「flat」那一行。
- 发现:x5 耦合模块上,前端越窄,采样点上的串扰 RMS 越大(最差 lane:平坦 3.26 mV、64 GHz 3.67、32 GHz 4.82、16 GHz 5.96),所以 32 GHz 极点让 x5 丢 0.050 UI 而 x1 只丢 0.030。
  机制量过了:最近邻的 FEXT 脉冲是一对正负尖峰,正峰在受害 lane 峰值前 0.594 UI;极点把峰压低(23.8 → 13.5 mV)、把尾巴拉长,而采样点正落在尾巴上 —— 受害峰值处 1.35 → 2.10 mV,按波特间隔取的 RMS 1.758 → 2.780 mV(记在 `cairn/crosstalk.md`)。
- 决定:前端带宽是硬件,**不随速率缩放** —— 配置写绝对值 32 GHz,示例 07 降到 4–24 GT/s 时各点仍是 32 GHz(`cairn/receiver.md` 决策记录)。
- 修:示例 09 训练表的参考行一直取扫描里的「flat」那一行;配置带极点后它与下面几行不是同一条链路了(0.7835 对 0.7514)。改成 bundled 链路自己(0.7534 / 209.1 mV)。
- 两个引擎在新配置上仍一致:示例 03 的三点 1.55 / 1.15 / 0.80,示例 06 五点 0.78–1.19;串扰变大的那一点(x3 −14 dB,采样点串扰 1.9 → 5.9 mV,统计 BER 1.42e-5 → 4.53e-5)时域跟着走,比值 0.88(80 误码)。
- ROADMAP 新增 P3 #7:噪声算在前端输入的口径,模块配置没在 1e-15 下扫过(用户定的是采样点口径,所以不挡结论)。
- 指纹:4484 个值里 **1486 个动了**,全部在 bundled 配置下;合成链路的 0 个(它们不读 bundled 配置的接收机)。
- 16 个示例的期望输出全部重录;README、ROADMAP 与各专题文档里引用的数字逐处更新,标题性的数字留了「此前平坦前端 …」的对照。
- 测试:新增 `test_bundled_front_end_bandwidth_is_the_preset`;reach 测试改为 40 mm 过 / 45 mm 不过,并留着平坦前端 50 / 55 mm 的对照;敏感性测试加了「配置自己写带宽 = config、不写 = flat 行」。

## [0.19.8] — 2027-01-01 — 第九次体检 B 组:CI 指纹守卫的洞(不动数)

ROADMAP P2 #7 做完已删。只改 `tools/`、`ci.yml` 和测试;指纹 4484 个值相对 0.19.7 逐位不变。

- **没跑的推送现在会被判**。头提交信息带 `[skip ci]` 的推送 GitHub 不启动工作流,下一次推送以它的头为 base,它带来的未标记动数提交永远漏过。
  `tools/fingerprint_base.py --slug owner/name` 向 GitHub 问上一个 head 上有没有 fingerprint 的结论(成功、失败或正在跑都算;取消、超时、没跑不算),没有就沿第一父链往回找到最近一个有结论的提交,中间的提交并进本次范围;
  分支上找到 main 为止,整条分支从与 main 的分叉点重新判。GitHub 一侧是实测到的:本版头两个提交的说明里引用了这个标记,两次推送都没有启动工作流。问不到 GitHub(没有 `gh`、没有权限)时打 `::warning::` 并用旧行为。fingerprint job 加了 `checks: read` 权限。
- **交叉合并**(main 合并了分支、分支也合并了 main,两个合并基):`git merge-base --octopus` 按提交日期挑一个,把 git 自己干净的合并判红、把丢掉一侧已标记改动的合并判绿。
  现在取全部合并基;两个时先把它们的指纹合并成一个虚拟基(git 的 recursive 策略同样做法),多于两个时每一侧都算动过、合并必须自己带标记。两种日期顺序都进了测试。
- **标记只读第一行**:`git log --format=%s` 是第一段,标题后不空行时正文里的 `(numbers-move)` 也算;合并默认标题里的分支名(`Merge branch 'fix(numbers-move)'`、`Merge pull request #7 from o/fix(numbers-move)`)也算。
  `subject_of` 取第一行,并去掉合并标题里的分支名 / URL;有意写在合并标题后面的标记照常认。
- `ci.yml` 不再把 `github.ref` 等事件字段拼进 shell 命令行(分支名 `x";echo${IFS}INJECTED;"` 会被执行),改经环境变量传。
- `tools/vendor_check.py`:只有纯 import 语句才算「重定位的 import」(`import os; os.environ['X'] = '1'` 原来也算);`.py` / `.yaml` 以外的文件、以及除文档串 / import / `__all__` 之外还有代码的包 `__init__.py` 报 DRIFT。现有 9 个文件的结论不变(8 verbatim、1 adapted)。
- `tools/fingerprint.py`:缺可选后端而跳过的用例会说出来,`--fail-on-skip`(CI 的 head 录制带上)时退出 1。没装 scikit-rf 时指纹是 4187 而不是 4319 个值、两边照样「逐位相同」,这是 spec_sources 验收我们的重新 pin 时发现并告知的。
- 小的:`fingerprint_walk.py` 每次录制留下的临时文件现在删掉;`--labels` 参数删掉(0.19.3 起不读);`record_at` 用 `--repo` 指的仓库而不是工具自己的。
- 测试 342 个(+4)。

## [0.19.7] — 2027-01-01 — 第九次体检 A 组:测试没守住的地方(指纹新增 165 个值,原有的不动)

第九次体检(三路只读审查,0.19.1–0.19.6)分四组;这一版只做 A 组,B / C / D 三组记在 ROADMAP(P2 #7、P2 #8、P3 #6)。不改源码。

- **用秒比抖动等于没比**。`pytest.approx(x, rel=…)` 默认还带 `abs=1e-12`,而抖动以秒计在 1e-13–1e-12:全套 59 处断言靠这个 1 ps 的地板成立,包括铁律 2 的测试文件。
  把合成的残余整体乘 1.5,46 个时钟测试里 43 个照过。`tests/conftest.py` 现在把 `pytest.approx` 的默认 `abs` 设为 0(`tests/test_approx.py` 守着):同一个变异下 14 个红。
  59 处里只有一处结果变了:`test_local_pll.py` 的漫游合成 RMS(454 fs 对 500 fs,写的是 8 %)。查了不是缺陷,是 4 块下一个种子的散布(各种子 466–514 fs,闭式 510 fs);改成 64 块对闭式,2.6 % 内。
- **`test_local_pll_jitter_dominated` 比的是 2.2e-2 的点**:相噪抬 30 dB 时抖动单独就超过 1e-4 的目标,噪声调谐静默停在区间下端。`_tuned` 现在遇到区间端点就报错;
  链路改成抬 24 dB(抖动单独 3.4e-5,调到 1.000e-4)、300 万符号,8 个种子 0.83–1.21(60 万符号时 0.53–1.20:200 kHz 环路让抖动很慢)。
- **指纹看不见第一块之后的分块合成**:原有 8 个时域用例都是 2 万符号、落在一个 2^18 块里,没有漫游、杂散、本地 PLL;0.19.6 的第二个提交(预热顺序)改了时域结果,指纹「4319 个值逐位不变」。
  加三个 2^12 一块的合成用例(漫游 + 跟踪器;预热两块的带延时、带 PI 的跟踪器;杂散 + 树 + ρ = 0.9 + 本地 PLL),各走两个引擎并记一份合成摘要:4319 → 4484 个值,原有的逐位不变。把预热顺序改回去,现在动 4 个值。
- 小的四处:告警只报一次的子进程测试读的是已安装的包(现在把本仓库的 `src` 放进 `PYTHONPATH` 并断言读到的是它);第二个「并行 = 串行」用例在单核机器上是串行比串行(钉住核数,断言进程池以 3 个 worker 启动);
  `run_examples.py` 把跳过的示例算成已运行(两个都跳过时印「2 of 2 examples ran」),现在单列 skipped,CI 带 `--fail-on-skip`;`example_drift.py compare` 对空目录或不存在的目录印「0 output(s) match」退出 0,现在退出 2。
- `fingerprint_base.py` 在强推后取回旧头的那条路径(CI 实际走的)没有测试,补了一条(裸仓库当 origin);`ci.yml` 里「每条路径都有测试」的注释改成实情:`record_at` 只有 CI 自己在跑。
- 测试 338 个(+3)。

## [0.19.6] — 2027-01-01 — 分块合成的缝:量出来,修掉(动数:只动带跟踪器的时域值)

- **量了**(ROADMAP P2 #0,「块缝未折算到 BER」挂了两个月):缝不是无害的。各块的噪声相互独立,跟踪器的状态却跨块延续,缝后约 1/α 个边沿里残余 = 新块的漫游 + 旧块的漫游。
  x16 模块缝后 σ ×1.44、约 2000 UI 回落(每块的 0.98 %);把逐位置的 σ 代进统计引擎再平均,时域该数到的误码是:1e-4 处 ×1.04、1e-6 ×1.22、**1e-8 ×2.35**(超出铁律 3 的 2×)、1e-12 ×73。
  漫游主导的测试链路直接数:1e-6 处 845 误码挤在 15 簇里,是统计引擎的 **21 倍**。没有漫游的 x1 不受影响(缝后 σ ×1.00)。
- **修一:跟踪器进块即稳态**。块内噪声是周期实现的一个周期,跟踪器用本块自己的末尾预热(36 个时间常数,至多四块)。修后 x16 模块缝后方差 / 远处方差 0.997 ± 0.022(4000 条缝),
  合成残余的尾 2–4.5σ 是高斯的 0.95–1.10 倍(修前 4σ ×1.99、4.5σ ×6.57),时域 / 统计 1e-4 处 1.02、1e-5 处 0.87。
- **修二:杂散解析地过路径**(量的时候发现的第二个毛病)。杂散对一块不周期,却和噪声一起过分块的循环滤波:树延时在每块开头读到块末尾的相位。
  −10 dBc @ 2 MHz 经 800 ps 树,闭式残余幅度 101 fs,缝后头几十个边沿 11–18 ps,默认块长下 RMS 154.6 对闭式 71.6 fs。现在每条杂散按它自己频率上的传递函数过时钟路径与跟踪器,
  修后 RMS 71.59 fs、峰值 105 fs,也没有起始瞬态。bundled 配置的杂散原始幅度 0.025 fs,看不出差别。
- **测试**:缝后方差 = 远处方差(1600 条缝,修前 2.40,修后 1.009;带延迟与 PI 步长的跟踪器同样);杂散经树延时与跟踪器后峰值不超过闭式幅度 + 8σ、RMS 2 % 内;
  `test_wander_dominated_with_tracker` 换了链路:漫游转角 20 MHz、跟踪 50 MHz、2^12 一块、400 万符号(976 条缝、约 290 簇误码),判据收紧到 0.75–1.5。
  12 个种子下修后 0.91–1.09、修前 2.09–2.96。原来的链路(2 MHz / 5 MHz、1e6 符号)在默认块长下只有 3 条缝、约 60 簇,修不修都可能过。
- **审查后补的两处**(第九次体检在本 PR 合并前发现):预热需要超过一块时,初稿先喂整块、后喂不足一块的尾巴,接头处不连续 —— 预热长 1.02 块的跟踪器进块时方差只有 0.74。
  改成先尾巴、后整块,修后 1.00(1.02 块与 2.05 块两个用例进了测试)。另:新测试里两条「RMS 在 2–3 % 内」的断言是用秒比的,`pytest.approx(rel=…)` 默认还带 `abs=1e-12`(秒制下是 1 ps),
  等于没比;改成比值。其中 ρ < 1 的那条原来就不该成立:发端杂散的两份(共模的、时钟自己的)同频,一次运行里按抽到的相位做相量相加,RMS 不是闭式的功率和(那是对相位的平均) —— 测试改成与「抽到的相位下各项的相量和」比。
  第三处:漫游测试的初稿只把块长改成 2^14,而漫游频带的下限默认是 fs / 块长,链路跟着变了(残余 3269 → 4494 fs),噪声调谐触底、实际比的是 2.81e-4 的纯抖动点;12 个种子里修后 9 个过、修前 4 个也过。换成上面那条链路,并断言统计引擎的点确实是 1e-4。另补了「不足一块的运行」的缝后方差用例(变异后读 2.46)。
- **指纹**:4319 个值里 12 个动,全是带跟踪器的时域值(x1、`qdr_phase_rj`、`qdr_tx_dcd` 的 time/0 四项);统计引擎的 4307 个值逐位不变。
- `block_step_ratio` 仍报,但含义写明:块是独立实现,有色的残余跨缝一步本来就大,它不是毛病的量度。ROADMAP P2 #0 删除;新开 P2 #6(最深的一致性点不含漫游)。

## [0.19.5] — 2026-12-31 — 重新 pin spec_sources@76f321f:时钟表按键读(不动数)

- **spec_sources#83 有了结果**:本库 0.19.0 报回「教程 slide 57 的 Phase-1 / Phase-2 是两根前向时钟线各自的相位」,上游重读公开教程后同意,改了 `ucie.forwarded_clock` 的 note 与 quote,
  并新增两条:`ucie.forwarded_clock_by_rate`(那张表按速率读)、`ucie.forwarded_clock_phase_ui`(derived:角度折成 UI,两档的两根线都相隔 1 UI)。
- **重新 pin**:bbc0ccb → 76f321f。vendor 的三个文件里只有 `data/ucie.yaml` 的内容变了(18 → 20 条),原有条目的值与单位一条没动;CI 的 vendor-drift 在新 pin 上核对。
- **哪些速率有四分之一速率时钟,按键读**:`spec.forwarded_clock_table()` / `spec.quarter_rate_gtps()` 对那一条表做 `ref`(只查,不抄数);引擎里写死的 `QUARTER_RATE_GTPS = (24, 32)` 删掉。
  告警文字里的出处从 `ucie.forwarded_clock` 改成 `ucie.forwarded_clock_by_rate`。
- **测试**:配置按方案推出的时钟频率(速率 / 2、速率 / 4)在表列的每个速率上等于表值(六个半速率、两个四分之一速率);两档的两根线相隔 1 UI。
- **记录**:`cairn/forwarded-clock.md` 补上上游指出的原文没说的三件事(角度相对谁、rate/4 时每一相是不是差分、slide 57 与 58 没有互相指明);ROADMAP P3 #2 的「等上游」删掉。
- 指纹不变(4319 个值);测试数不变(331)。

## [0.19.4] — 2026-12-30 — 第八次体检 D 组:测试与记录(不动数)

- **CI 里永远跳过的两个测试**:`tests/test_verdicts.py` 里两个要 dash 的测试,test job 没装 dash、gui job 只跑 `test_gui.py`,哪个 job 都不跑。
  gui job 现在跑所有 `importorskip("dash")` 的测试文件(41 条,此前只有 `test_gui.py` 的),并且有 dash 测试被跳过就报错。
- **守不住注释的断言**:`test_bundled_verdicts` 最后一行把眼宽和目标又比了一次(`res.passes` 已经比过)。改成它注释说的事:钉住的眼宽离目标 > 0.001 UI、裕度离零 > 0.002,容差不会跨过判定线。
- **「并行 = 串行」少了一道守卫**:`cairn/engines.md` 写「CI 的 base 对 head 每次推送都在核」,只在 0.18.6 那一次成立(此后两边都并行记)。文档加更正;
  `test_parallel_lanes_are_bit_identical` 加第二个用例:4 + 1 备用、坏一条、带 FEXT / NEXT 与反向 lane 相位的模块,`workers=0` 对顺序跑逐位相同。
- **`workers = 0` 两处意思相反**:GUI 的 `--workers` 是任务池(0 = 就地跑),`sim.workers` 是一次运行里各 lane 的进程数(0 = 每核一个)。不改行为,在命令行帮助、schema 注释、`cairn/gui.md` 与 USAGE 写明。
- **漏出的告警**:`test_the_eye_width_tier_is_a_rate_range` 在 28 GT/s 上触发的 raw-BER 表外告警进了测试总结,而且只在此前没有别的测试问过 28 GT/s 时才出现(与顺序有关)。现在测试自己清记录并断言每个速率恰好出哪条告警。
- **杂项**:`run_examples.py` 的编号一个都没匹配到时退出 2(此前 `--smoke 99` 什么都没跑、退出 0);`fingerprint.py` 里判断 `res.worst is None` 的分支删掉(`worst` 无活 lane 时是抛错,从不返回 None;输出不变);
  两处 docstring 改成与测试一致(`test_quarter_rate_clock_with_quadrature_skew`;`fingerprint.py` 的合成用例清单补上 QDR 三个与 NEXT 相位);`test_forwarded_clock.py` 里指向已被重用的「P2 #4」的引用改指专题文档。
- **ROADMAP**:P2 #5(第八次体检余项)做完删除;P2 #0 原题「性能」改成它实际剩下的一项(块缝未折算到 BER),性能的结论与剖面数字搬进 `cairn/engines.md`;顶部编号说明写明 P2 #4 被重用过。
- 指纹不变(4319 个值);测试数不变(331),其中一条多了一个用例。

## [0.19.3] — 2026-12-30 — 第八次体检 B 组:CI 指纹守卫的五个洞(不动数)

- **force-push 后被改写的提交逃过审查**:此前拿旧 head 当比较基准,它不是新 head 的祖先。没带标记的动数提交先红,`--amend` 后 force-push 两端指纹相同,就绿了;
  退回父提交反而红,且没有提交可补标记。现在基准必须是祖先:main 上取新旧 head 的 merge base,其他分支整条从与 main 的分叉点重判;走查工具拒绝不是祖先的基准。
- **功能分支合并 main 后误红**:main 的提交被整段重走,13 个就超过 `--max-walk` 12。现在 main 以外的分支不为已在 `origin/main` 上的提交负责(`--exclude`);
  测试里那次推送只需录 2 份指纹(main 的 tip 与 merge base),不是 14 个提交各录一遍。
- **合并提交现在也判**:不带标记的合并提交(PR 上 GitHub 的合成合并也是)与两个父提交指纹的**三方合并**比。合并自己带来的值、丢掉一边动的数、
  把两边对同一个值的不同改动合在一起,都要在合并提交的标题里带标记。此前合并从不判:M 带标记、U 没动、合并自己改了数 → 通过。
- **PR 标签 `numbers-move` 不再读**:它只放行 PR 那次运行,合进 main 后的 push 运行读不到,main 红。只留提交标题里的标记这一种放行方式;
  给了标签时工具打一行说明。`ci.yml` 的 PR 触发类型去掉 `labeled / unlabeled`。
- **选基准的逻辑搬出 `ci.yml`**:新工具 `tools/fingerprint_base.py`,六条路径(PR、普通 push、首推、指向 main 历史的分支、两种 force-push)加三种报错各有临时仓库用例。
- 带标记的提交不再录指纹(它本来就可以动数);同一棵树的提交共用一次录制 —— 跟得上 main 的 PR,合成合并与 PR head 同树,不重录。
  同一棵树出现两份不同的指纹时报错(指纹在这台 runner 上不可复现)。
- 量:把七处修正逐一撤掉,各有一条测试变红(合并不判、只按「等于某个父提交」判、不排除 main、不查祖先、标签放行、force-push 用旧 head、不设排除)。
  在真仓库上对上一次合并(16adcf6 → 3a1ebca)试跑:269ce1e 带标记不判,合并提交 0 个值动,没有重录任何指纹。
- 没有堵的一种(记在 `cairn/architecture-invariants.md`):两端指纹逐位相同的范围不走查,功能分支合并 main 时丢掉 main 动的数,在该分支自己的 push 运行上是绿的;
  PR 运行与 main 的 push 运行会红。
- 测试:`tests/test_fingerprint.py` 的走查用例改用「指纹是树的函数」的临时仓库(每个值一个文件),新增 3 条(合并本身、main 的提交归 main、选基准的每条路径),CLI 那条重写成覆盖两个工具。
  ROADMAP P2 #5 删掉 CI 守卫一半,剩 D 组。

## [0.19.2] — 2026-12-27 — 第八次体检 C 组:QDR 下发端误差走泄漏、报表显示确定性偏移、判定的三处边角(只动 QDR 的合成路径)

- **QDR 下发端占空比误差取错了音调**(动数,只在 `forwarded_qdr` + `tx_dcd_ui` 上):
  四个沿上它是 (−, −, +, +)·d/2,fs/4 的音调;0.15.0–0.19.1 按 DDR 的 fs/2 泄漏取值、四相均分。
  新的 `ForwardedClock.tx_pattern_at_sampler_ui` 把任意周期的发端图样逐音调过共模泄漏 E(1 − ρG)(有本地 PLL 时全部显现)。
  x1 + QDR:`tx_dcd_ui` 0.04 → 四相 −0.0434 / −0.0081 / +0.0434 / +0.0081 UI,眼宽 0.7191 → 0.7011 UI;0.08 → 0.6524 → 0.6142 UI。DDR 不变(∓0.0333,0.7191 UI)。
  闭式与「图样过模型自己的时钟路径和跟踪器取稳态」逐项相等(1e-6 UI 内)。
- **新配置项 `clocking.tx_qdr_quadrature_ui`**(source: model):发端的 I/Q 误差,对 4 路交织的数据与时钟共模,(−, +, −, +)·q/2、fs/2 的音调,经同一个泄漏。
  x1 上 0.02 / 0.06 UI 落成 ∓0.0167 / ∓0.0500(×1.67),眼宽 0.7524 / 0.6858 UI。`qdr_quadrature_ui` 的说明收窄为收端一侧(两线失配、收端自身,1:1)。
  发端与收端的图样独立,按展开最宽的符号配对相加。GUI 表单加了这一项。
- **报表与 `--sensitivity` 显示确定性偏移**:报表在抖动表旁列出各时钟相位的偏移与它们张开的宽度(JSON `sampling_offsets`,不进 RMS 的功率和);
  `dcd_ui`、`tx_dcd_ui`、`qdr_quadrature_ui`、`tx_qdr_quadrature_ui` 非零时是敏感性旋钮(此前按「不动 RMS」被滤掉:0.06 UI 的偏差费 0.058 UI,报表里看不到)。
- **判定**:
  - 眼高 / 眼宽目标为 0 时配置拒绝(此前通过校验,`StatResult.margin` 除以它,`.worst`、报表与 GUI 抛 ZeroDivisionError)。
  - `forwarded_qdr` 用在 24 / 32 GT/s 以外的速率时告警一次(原文只在这两档列了 rate/4;两个速率写在 `QUARTER_RATE_GTPS`,由测试钉在 `ucie.forwarded_clock` 的 quote 上);照样运行。
  - 表外速率的告警在 `sim.workers` > 1 时每个 worker 各报一次(28 GT/s、3 lane、3 worker:4 次)→ `run_link` 先解析目标,1 次。
- **过时的注释**:`dcd_ui`「DDR 奇偶」→ 上升沿对下降沿(QDR 是 (0, 1) 对 (2, 3));`tx_dcd_ui`「没有本地 PLL 时抵消」→ 经树的泄漏(理想树为零,x1 的树 ×1.67);
  `cairn/forwarded-clock.md` 里同一句旧口径加了更正说明。
- 指纹:原有 4265 个值逐位不变;新增合成用例 `qdr_tx_dcd`(54 个值,共 4319)。示例 15 末尾加了发端误差一节,其余示例输出不变。
- 测试:新增 6 条(QDR 发端占空比误差对模型路径、发端 I/Q 误差、报表与旋钮、零目标、QDR 速率告警并钉住 quote、worker 下告警一次)。
  ROADMAP:P3 #2 改写;第八次体检没做的 B、D 两组写进 P2 #5(此前只在会话草稿里)。
- 报回上游:spec_sources#83(`ucie.forwarded_clock` 的 note 没写 45° / 135° 是两根线各自的相位,0.19.0 的读错由此而来)。

## [0.19.1] — 2026-12-26 — accept 闸门:撤回 0.18.8 会藏住今天的数的规则(第八次体检 A 组,不动数)

- **问题(第八次体检)**:0.18.8 给闸门加的历史规则里有两条在 0.19 下藏住了今天的数:
  - 版本号后紧跟的括号被跨过去,「**0.17.0(32 GT/s 1e-15)**:x1 +0.205 …」整句被当历史;
  - 以旧版本开头的行一直读到句末。
  `cairn/spec-sources.md:82`(今天 x1 / x16 / repair / x64 的裕度)与 `cairn/crosstalk.md:43`(x5 0.643 UI)因此不再受查。
  0.18.8 的重放看不到这一点:当时那两次转换里 0.17.0 还是当前版本。
- **撤回**:版本号后的括号不再跨过(只在「1e-27 时(…)」这类历史词后跨);「以旧版本开头的行」规则删掉。
  理由:「0.14.1(…):x1 +0.091」(历史)与「**0.17.0(…)**:x1 +0.205」(现行)写法相同,只有读者分得清,闸门宁可多报。闭合的版本区间仍算历史。
- **补洞**:
  - 历史词不在词中间匹配(「以前向时钟」「当时钟树」);
  - 历史词的段落到「,,」与句号也截止;
  - 「前」不再匹配「目前 / 当前」;
  - 「X(0.x 起 Y)」只在 Y 是同一个量(同单位、1.5 倍以内)时才豁免 X(「0.643 UI(0.17.0 起 32 GT/s …)」不再豁免);
  - 「= 0.12:」不读成版本号。
- **测试与工具**:`stale` 读被检查仓库自己的规范表(测试的临时表此前从没被读,豁免靠的是真仓库的表);拒绝信息按文档数去重(此前同一行可重复上百次)。
- **量法**:
  - 同一份今天的文档(版本 0.19),被检查的数:0.18.7 工具 2771 个,0.18.8 工具 2578 个,本版 2656 个。
  - 把示例 13 的带符号裕度整体 +0.006:0.18.7 / 本版都拦下 `spec-sources.md:82`,0.18.8 漏掉。
  - 示例 08 的 0.643 → 0.633:0.18.7 / 本版拦 3 行(含 `crosstalk.md:43`),0.18.8 拦 2 行。
  - 重放 0.17.0 的转换(按不同行计):65(0.18.7)→ 36(0.18.8)→ 40(本版);0.18.0 那次 5 → 2 → 2。
  - 对刷新前的旧文档,本版比 0.18.7 少报的 19 条全是规范目标、带日期的记录行或符号相反的数,没有真过时的引用。
- 测试:新增两条(历史词单独成词、到子句为止;读被检查仓库的规范表并去重);原「以旧版本开头的行」那对测试改成必须报。
  ROADMAP P3 #5 改写为新数、余下的误报与漏报。

---

## [0.19.0] — 2026-12-26 — QDR 按教程 slide 57 的正交两线建(动数:只动 QDR)

- **核对**:spec_sources 的 `ucie.forwarded_clock` 记了「rate/4 时 4 路交织、相位 45° / 135°」,本库 QDR 的采样相位是 0 / 90 / 180 / 270,对应关系 0.17.0 起标「未核实」。
  读了公开的 Hot Chips 2023 教程 slide 57(不是规范本身):表里 Phase-1 / Phase-2 两列是框图里 TXCK → RXCK 的**两根时钟线**,rate/2 时 90° / 270°(互补),
  rate/4 时 45° / 135°(**相差 90°,正交的一对**);角度按时钟周期计,Phase-1 两种情况下都在 0.5 UI(数据眼中心)。
  所以四个采样相位就是两根线的上升、下降沿轮流,0 / 90 / 180 / 270 与 45° / 135° 说的是同一件事;但**每个 UI 都有沿**。
- **被推翻**:0.15.0–0.18.8 把 QDR 当一根时钟、边沿 2 UI 一个、其间内插(cos²(πf/fs) + 镜像 fs/2 − f,`JitterBudget.edge_alias_s`,杂散镜像)。
  这个假设给出 x1「改善」:残余 365.5 → 334.2 fs、眼宽 0.783 → 0.798 UI;按 slide 57 不存在。
- **改动**:`ForwardedClock.h_edges`、`_edge_alias_s`、`JitterBudget.edge_alias_s`、时钟路径上的抽取内插与 QDR 杂散镜像都删掉;QDR 与 DDR 用同一个 `g_clock`。
  保留并改写说明的:`qdr_quadrature_ui`(Phase-2 偏离 Phase-1 的 90°)、`qdr_phase_rj_s`(收端相位发生器的白抖动)、四相偏移。报表少一行「QDR edge sampling」。
- **数字**:指纹 4265 个值里动了 42 个,全在两个合成 QDR 用例(`qdr_dcd_skew`、`qdr_phase_rj` 各 21);5 个 bundled 配置(都是 DDR)逐位不变。
  示例 15:x1 QDR = DDR = 365.5 fs / 0.7835 UI,x16 模块 331.6 fs / 0.7639 UI;q = 0.02 / 0.06 UI 费 0.0178 / 0.0578 UI;相位发生器 100 / 200 fs → 378.9 / 416.6 fs、0.7773 / 0.7598 UI。
  其余 15 个示例输出不变。
- 测试:`test_quarter_rate_clock_is_seen_once_per_ui_like_ddr`(两种剖面、ρ = 0.9:预算、杂散、合成与 DDR 逐位相同;wu19 的 8 条杂散项非空),
  替换了只对内插假设成立的混叠闭式 / 合成测试与杂散镜像测试(后者在无杂散的剖面上曾是空比较:`len(images) == len(ddr.spur_terms())` 两边可都为 0)。
- 文档:示例 15 说明、README 第 15 行、ROADMAP P3 #2、`cairn/forwarded-clock.md` 的 QDR 一节(更正说明保留旧数)、USAGE、schema / GUI 字段说明。

---

## [0.18.8] — 2026-12-26 — accept 闸门认得标为历史的旧值(ROADMAP P3 #5,不动数)

- **问题**:文档改数时把旧值留作历史(「1e-27 时 0.709」「此前 88 / 119.9」「331.5 fs(0.18.0 起 331.6)」),而 `tools/example_drift.py accept` 只认带版本号的标注,
  每次动数都把它们当成过时引用:0.17.0 的 BER 改动一次 593 条、0.18.0 的剖面重导 25 条,只能逐条核过再 `--force`。
- **新规则**:
  - 由词开头的历史段(「此前」「以前」「原来」「旧值」「当时」「1e-27 时 / 下」「at 1e-27」「before 0.x」)延到句段结束,遇「现在 / 今天 / now」提前回到今天;
  - 「数字(0.x 起 数字)」里括号前的数字是被替换的旧值(括号里只有说明、没有数字时不算:「226.5 fs(0.13.7 起剖面本身…)」是对现值的说明);
  - 「0.714 at 1e-27」里紧跟标注的数字是旧值;
  - 闭合的版本区间收尾括号(「(0.14.1–0.16.1)正相反:…」)标定其后的句段;单个「(0.14.0)」不算(它也常是对现值的 since 注);
  - 以旧版本开头的行(「0.13.3 重跑:…」)是一条带日期的记录,到句末为止;
  - 写成表里两位小数的规范值(「连 0.75 UI 也都过」)是引用规范表;带符号的引用保留符号(「+0.144」不再匹配另一行印的「−0.144」,不带符号的「22.7 dB」仍不计符号)。
- **量法**:写了重放脚本:文档取转换提交、输出取父提交 → 转换提交,用新旧两版工具跑。
  0.17.0(f868f3c):593 → 185 条(65 → 36 行);0.18.0(d863d62):25 → 10 条(5 → 2 行)。
  反向核对:对**刷新前**的文档(当时真过时的引用),新工具少报的 30 条全是规范目标「0.75 / 0.65 UI」或带日期的历史记录行,0.18.0 那次一条不少。
  试过的「新输出里仍印着这个数就不报」被撤回:三位小数的裕度常与别的配置撞值,会把真过时的「+0.091」放过去。
- 测试:三条新测试,每条规则一对(历史写法不报、同一个数写成现值照报)。ROADMAP P3 #5 改写为新数与余下的误报类型。

---

## [0.18.7] — 2026-12-26 — 因果性探针也查先进封装(第七次体检收尾,不动数)

- `tests/test_structure.py::test_causal` 此前在 LC 延时前**整一个 UI** 处截止。先进封装 2 mm 线的延时只有 0.31 UI,窗口为负,x64 spare 被跳过 —— 先进封装的因果性从没测过。
- 量过:直通脉冲从延时本身开始(1 UI 的符号从 t = 0 起),整 UI 的保护过宽。改为延时前 1/8 UI:今天最坏 8.8e-4 主光标(x16 模块 / repair;x64 6.5e-4、x1 8.1e-4),
  阈值从 0.006 收到 0.002(2.3×);把每个脉冲提前 1/4 UI 的变异在五个配置上都被抓住(0.46–0.59 主光标)。
- 串扰脉冲仍用整 UI 的保护:耦合线估计把快模放在平均延时之前 τ_d,是真实的提前到达(1/8 UI 处 7.6e-3 / 8.4e-3 峰值,1 UI 处 9.6e-4)。
- 第七次体检的 36 项全部处理完;ROADMAP P2 #5 删除。

---

## [0.18.6] — 2026-12-26 — 模块的 lane 并行(ROADMAP P2 #0,不动数)

- **找热点**(cProfile,x16 模块 14.4 s):`_shift_add` 3.5 s(39.6 万次调用,每次约 9 µs)、块核 `small_kernels` + `np.convolve` 约 3.3 s、`log10_tail` 2.0 s(scipy `log_ndtr`)。
  单 lane 内逐位不变已到头:`_shift_add` 每步至少六个 numpy 运算;预分配双缓冲的原型在 400 条随机链上逐位相同,但耗时不变(0.07 对 0.07 s),没有合入。
- **`sim.workers`**(默认 1;0 = 每核一个):`run_link` 先算出每个 lane 的去重 key 与响应,再把**不同**的 lane 交给进程池(`_run_lanes` / `_run_lane`),
  最后按 lane 顺序装配。每个 lane 的运行自成一体、确定性,结果逐位等于顺序跑。4 核实测:x16 模块 11.9 → 3.6 s(3.3×)、x5 耦合模块 8.2 → 3.1 s(2.6×)。
- **指纹用它记**:`tools/fingerprint.py` 的配置以 `workers=0` 跑,记录 45 → 27 s;与顺序记的 0.18.5 指纹 4265 / 4265 逐位相同。CI 的 base 由旧工具顺序记、head 并行记,
  每次推送都在核「并行逐位相同」这条承诺。
- **进程启动方式**:显式用 fork(Python 3.14 起默认 forkserver)。forkserver / spawn 会在每个 worker 里重新导入调用方的 `__main__`,无 `__main__` 守卫的示例脚本会每个 worker 重跑一遍、stdin 喂的代码起不来(试过后撤回);
  fork 一个多线程进程有 DeprecationWarning(lane worker 不持锁)。Windows 只有 spawn,调用方需 `__main__` 守卫。
- 测试:`test_parallel_lanes_are_bit_identical`(3 条不同 lane,workers 2 对 1:眼宽、眼高、log BER、相位、浴盆、光标逐位相同;`workers=-1` 被拒)。
  schema 校验与 GUI 表单各加一行(`sim.workers`)。文档:ROADMAP P2 #0 重写为重量的数与结论、`docs/USAGE.md`、`cairn/engines.md` 新节。

---

## [0.18.5] — 2026-12-26 — 第七次体检 C 组:文档过时(不动数)

- **铁律 2 的论证重写**(`cairn/architecture-invariants.md`):旧句「把前向时钟当独立时钟会把 186 fs 全算进去,错一个数量级」在 bundled 链路上不成立。
  新算的 x1:ρ = 0 时理想树泄漏 0 → 261.9 fs、残余 299.9 → 398.2 fs(+33 %);bundled 30 ps 树残余 365.5 → 385.3 fs(+5 %) —— 错在看不见「泄漏由树决定」这个机制,不是一个固定倍数。附更正说明。
- **与 ROADMAP 矛盾的知识文档**:`cairn/receiver.md` 说前端翻转带宽「1e-15 下未重算」,改为 0.17.0 的重扫(x16 repair 14.78–15.02、x1 与 x16 模块 13.61–13.84、x64 10.09–10.33 GHz)并指向新测试。
  `cairn/spec-sources.md` 的「原文若仍是 0.75…即回到 0.13」加更正:0.65 已核实,且 1e-15 下回到 0.75 UI 时 x1 / x16 模块 / x64 仍过。
- **当现状写的 1e-27 / 0.18.0 前的数**:x5 0.572 → 0.643(spec-sources)、QDR 4 相抖动眼宽 0.720 / 0.694 → 0.791 / 0.772、I/Q 0.019 → 0.018(forwarded-clock)、
  反向相位 ≤ 0.0011 → 0.0015 UI 与文件路径 0.02 → 0.01 mV(README、crosstalk)、Markulic f0/2 186 → 引擎带内 187.0 fs(100 Hz..f0/2 全段 189.7)与 226.5 → 227.2 fs(README、clock_profile)、
  x16 预算 331.54 / 331.56 → 331.62 / 331.63、x16 泄漏 0 ps 176.6;旧值都留作「1e-27 时 / 0.18.0 前」。
- **其余**:0.65 UI 两处仍写「二手转述、未核实」→ 标 0.16.1 起核实;一个不存在的测试名(engineering-pitfalls);两处「ROADMAP P1 #2」→ P2 #3;
  两个已回答的开放问题(随机 DCD、树对数据边沿);示例 14 标题与 README 那一行不再叫 x16 repair「薄余量」;示例 07 的「today one value」;`docs/USAGE.md` 补示例 13–15;
  代码里三处「survey」字样(GUI 抽屉标签、敏感性 Markdown 的说明、schema 注释)改为 spec 表。
- ROADMAP P2 #5 去掉 C 组;第七次体检只剩 `test_causal` 一项。

---

## [0.18.4] — 2026-12-26 — 第七次体检 B 组:测试缺口(不动数)

- **判定进了套件**:新 `tests/test_verdicts.py` 钉住五个 bundled 配置的判定、最差 lane 眼宽(±0.001 UI)与裕度(±0.002),并断言容差不跨目标线
  (16 点网格,共约 20 s)。此前只有 examples/expected 守模块判定(examples-full 有路径过滤、不是合并必需),套件里只钉了 x1;
  x5(0.643 UI,差 0.007)在 `test_statistical.py:92` 的 0.647 ± 0.01 里,容差跨过了 0.65 —— 收到 ± 0.002 并断言 < 0.65。
- **前端翻转带宽**:x1 一阶收端前端 13.5 GHz 不过(0.6449 UI)、14.0 GHz 过(0.6543),对应 ROADMAP P2 #2 的 13.61–13.84 GHz。
- **reach 的 2× 边**:`test_reach_is_within_2x_of_the_survey` 改用 bundled 时钟树、长度 45 / 50 / 55 mm:50 mm 过、55 mm 不过,50 / 25 = 2.00×,正压在判据边上;
  旧版用理想树、网格 10…60 mm 跳过 50 mm,docstring 还是 0.13(0.75 UI、没有长度通过)。
- **字面量守卫查决定判定的值**:铁律 1 / 5 的守卫此前只查 1e-27 与 0.75;加上 0.65 与「把 1e-15 赋给 BER」(裸 1e-15 也是 fs 换算系数,只按赋值查)。今天没有违例。
- **铁律 3 收紧**:三个约 1e-4 的点加 BER 窗(3e-5…3e-3,今天 4.7e-4 / 1.3e-4 / 3.6e-4);1e-6 点要求 ≥ 20 个独立簇(今天 35 误码 35 簇);每周深度测试断言统计 BER 在目标 ×/÷2 内、簇 ≥ 15。
- **空洞断言**:两处在比 0.0 == 0.0 的 BER:单 lane 对模块 lane 0 改比眼宽、log10 BER 与整条浴盆;默认引擎测试改在 log 域比目标(1e-15,不是 1e-27)。
- **新功能的直接测试**:报表 JSON 的 `clock_scheme` 与 `mask_criterion`、Markdown 的「8 GHz QDR」与判据句、GUI 页头的时钟行与判定卡的判据句、
  眼宽行的 off_table 注(20 GT/s)、`source_of` 的 survey 分支与三个目标路径。GUI 部分无 dash 时跳过。
- **vendor_check 的自测在 CI 里真的跑**:它们在测试 job 里永远因没有 sibling 而跳过;vendor-drift job 现在带着 sibling 跑 `tests/test_vendor_check.py`,跳过即红。
- 过时的测试 docstring / 注释:「51-100 %」→ 41–100 %、「1e-27 target」、「331.54 -> 331.55」、`bathtub_figure(..., 1e-27, ...)`、模块 docstring 的「1e-27 reach」。
- 没做:`test_causal` 仍跳过 x64 spare(2 mm 短于 1 UI 保护窗),留在 ROADMAP P2 #5。

---

## [0.18.3] — 2026-12-26 — 第七次体检 D 组:构建与记录(不动数)

- **构建(有期限)**:`pyproject.toml` 的 `license = { text = "MIT" }` 改为 SPDX 字符串 `license = "MIT"`,setuptools 下限 64 → 77(SPDX 写法要 77)。
  旧写法 CI 每次提示「2027-02-18 后不再支持」;新 wheel 的元数据是 `License-Expression: MIT`,构建不再有弃用提示。
- **原始剖面也核对 pin**:`tools/export_profile_to_nyquist.py --raw` 按 `pllsim export --clock-profile` 的写法重导 f0/2 文件;CI 的 vendor-drift 改为 `--check --raw`,
  四份剖面都和 pll_simulator@9f9c967 的新导出比(此前只比 `_to16g` 两份,原始两份仍被示例 10 与三个测试读)。本地:v0.9.7 上四份都相同;对 00e48a2 检出则报两份 Wu 不同(检测有效)。
- **记录有了测试**:`tests/test_records.py` 守 AGENTS.md ≤ 65 行、LOG 新条目在顶且每条 ≤ 20 行、pyproject / 包 / CHANGELOG 版本一致。LOG 里唯一超长的 10 月旧条目(段 3,22 行)合并两处折行到 20 行,文字不变。
- **过时的说法**:ROADMAP P3 #5 的「逐行配对未做」(0.13.9 已做;改为剩下的是历史数误报);`vendor_check.py` 与 `export_profile_to_nyquist.py` 的 docstring 写的 CI 行为;
  `docs/USAGE.md` 的 vendor_check 命令补 `spec_sources=...`;README 的 spec / vendor 两行与 pyproject 注释补上 vendored 的 spec_sources 表。
- **杂项**:`.gitignore` 补文档里出现的临时名(before / after / a / b / head / base `.json`、`diff.txt`、`new/`);examples-full 的 push 路径过滤补上它自己的 workflow 文件。
- ROADMAP P2 #5 去掉 D 组。

---

## [0.18.2] — 2026-12-26 — 第七次体检 A 组:指纹守卫的洞(指纹格式变,数值不变)

- **合并的豁免洞(0.18.1 引入)**:`fingerprint_walk` 曾让「合并进来的提交有一个带标记」就算整个合并带 —— 第四次体检关掉的「一个标记豁免整段」又按合并粒度打开了。
  现在范围是 base..head 的**每个非合并提交**(`rev-list --no-merges`),合并提交本身不判,合并进来的提交逐个裁定。
- **逐提交与自己的父提交比**:此前从 base 开始依次比,落后于 main 的 PR 会被算上 main 期间动的数(误红);现在每个提交只和它的父提交比,已知的 base / head 指纹复用。
- **标记只认标题**:正则此前搜整段提交说明,6320ed7 的正文引用了工具自己的报错「… carries (numbers-move)」,被当成带标记(3f621f1 因此算带)。
- **超过 `--max-walk` 的混合范围变红**:此前只打一行 warning、job 绿。
- **指纹记判定**:每 lane 加 `passes`、`margin`、`target_ber`、`target.<名>` =(值, 出处);每条链路加 `link`(passes、最差 lane、裕度、各目标的表 key)。
  体检时在 x1 上把眼宽目标改到 0.80 UI,判定翻成不过而指纹逐位相同;现在这类改动必须带标记。本提交因此带 `(numbers-move:`:指纹 3597 → 4265 个值,新增的 668 个全是新键(`None -> 值`),原有的 3597 个逐位相同。
- **CI**:PR 的 `labeled` / `unlabeled` 会重跑,`numbers-move` 标签真的能用;force-push 时按 SHA 取回旧 head 做 base(此前在 main 上退回 `HEAD^`,只比最后一个提交)。
- **测试**:合并带进来的提交逐个判(带标记 + 不带标记且动了数 → 红、点名)、只认标题、落后 PR 不误红、超限变红、CLI(`--head`、`--labels null`、`::error::` 与退出码)、指纹记判定与目标。
- **文档**:`cairn/architecture-invariants.md` 写明 CI 怎么守铁律 6;`cairn/engineering-pitfalls.md` 新节记 CI 守卫的七个坑;CONTRIBUTING 改为「标题带标记、合并提交不用带」。
  ROADMAP 加 P2 #4(main 无分支保护,要所有者开)与 P2 #5(体检 B / C / D 组余项)。

---

## [0.18.1] — 2026-12-25 — 指纹检查认得合并进来的 PR

- PR #5 合并后,main 上合并提交 84b4547 的 push 跑在指纹检查上红了:「1205 values moved and no commit in the range carries (numbers-move)」。
  main 的第一父链上只有这个合并提交,默认标题是「Merge pull request #5 …」,不带标记;带标记的 d863d62 在它的第二父那边,检查看不到。重跑也不会变绿。
- `tools/fingerprint_walk.py::marked`:合并提交自己不带标记时,读它合并进来的提交(`sha^1..sha^2`),有一个带标记就算带。
  可以这样信 PR 的标记,是因为 PR 的那次 CI 已经用 `--head` 逐个提交走过,不带标记却动了数的提交在那里就红。
  用 84b4547 的真实历史模拟 main 的 push 检查:「1205 values moved; every commit in the range carries (numbers-move)」,退出 0。
- 新测试:临时仓库里两次 `--no-ff` 合并,带标记的 PR 合并算带、不带的不算;0.18.0 那条测试里「合成合并不带标记」的断言改为带(它合并进来的提交带)。
- CONTRIBUTING 写明:改动在 `feat/*` 上开 PR 合 main;动了指纹的 PR 合并时,合并提交标题也带 `(numbers-move`。
- 84b4547 那次红留作记录;从下一次推到 main 起恢复。不动数:指纹逐位不变。

---

## [0.18.0] — 2026-12-25 — 时钟剖面按 pll_simulator v0.9.7 重导(numbers-move,issue #4)

- `src/d2d_link/data/clock_profiles/` 的四份剖面重导自 pll_simulator v0.9.7(`9f9c9671`):原始两份用 `pllsim export <预置> --clock-profile`,
  `_to16g` 两份用 `tools/export_profile_to_nyquist.py`。先在旧版本上校准:`_to16g` 在 00e48a2 上重导与入库逐值相同;原始两份 Wu 逐值相同、Markulic 差在 1e-14 dB(浮点舍入)。
  原始两份的 source 行原来引用 `67fe1c7`(squash 前的分支头,不在 main 历史里),现在是 `pllsim 0.9.7, commit 9f9c9671da48`。
- 剖面怎么变(与 issue 量的逐项相同):Markulic 曲线 −0.63 dB @ 19 MHz … +0.30 dB @ 200 kHz,整个文件积分的抖动 188.82 → 189.66 fs(`_to16g` 228.63 → 229.32);
  Wu −0.19 dB @ 5.8 MHz,92.68 → 91.32 fs(`_to16g` 123.41 → 122.39),**小数杂散 62.4 kHz −65.59 → −118.24 dBc**、13 MHz 附近三条 −86.4…−100.4 → −151.4…−153.5 dBc。
  `_to16g` 在 f0/2 以上积分的抖动不变(128.13 / 81.29 fs),16 GHz 处的 L 不变(−145 / −154 dBc/Hz):0.13.0 那条取决于「f0/2 以上是什么」的结论不受影响。
- 判定一个都没变。指纹 1205 / 3597 个值动了,都在末几位:x16 模块残余 331.54 → 331.62 fs(本地 PLL 的杂散项 1.8 → 0.0015 fs、本身 87.6 → 87.4 fs),
  x1 发端带内 226.5 → 227.2 fs,示例 04 的 1 kHz 残余 257.0 → 256.4 fs(原先其中 19.0 fs 是杂散),示例 06 本地 PLL 点 1.22 → 1.19;bundled 裕度在第四位以后。
- vendored 的 `pllsim/colored.py`、`pllsim/jitter.py` 与 v0.9.7 逐字节相同,只把文件头的 pin 从 00e48a2 改到 9f9c967;CI vendor-drift 的 pll_simulator 检出同步,
  这样 vendor_check 与 `_to16g` 的重导核对用同一个检出。示例 04 的说明句改为杂散已低 53 dB。
- CI 指纹:PR 上 checkout 的是 GitHub 合成的合并提交(第一父 = base),`fingerprint_walk` 的 `base..HEAD` 只有这一个不带标记的合并提交,
  PR 自己提交里的 `(numbers-move` 读不到(本 PR 第一次跑就红在这里;`labeled` 事件也不会重跑)。`fingerprint_walk.py` 加 `--head`,CI 在 PR 上传 PR 的 head,
  范围就是 PR 自己的提交,与 push 一致;新测试在临时仓库里造一个合成合并核对。

---

## [0.17.3] — 2026-11-17 — 重新 pin Halo_Serdes:c13da1e → 6516f1c(不动数)

- vendored 的四个 Halo 文件(`channel/analytic.py`、`response.py`、`touchstone.py`,`core/waveform.py`)换到 Halo_Serdes@`6516f1cce0f7da6461b599c7f818b381657b8a64`
  (main;中间 376 个提交,这四个文件只改了两个):
  - `touchstone.py`(bd927f9):`import_diff_network` 收 1 / 2 / 4 端口或 8 以上 4 的倍数(每 4 个端口一条差分 lane,PyBERT 约定);8 / 12 端口读法不变。
    旧 pin 上 16 端口文件报 `ValueError: unsupported port count 16 (need 1/2/4/8/12)`。
  - `response.py`(8509967):`trim_impulse` 加可选 `osr` / `isi_tol`(按 ISI 尾巴延后截断点,Halo P1 #42);本库只用 `freq2impulse`,不调它。
  - `analytic.py`、`waveform.py` 只改文件头的 SHA;`response.py` 仍是 adapted(一行 import)。`tools/vendor_check.py` 的出处头同步(上游这段没改它),CI vendor-drift 的检出 pin 同步。
- 新测试 `test_sixteen_port_differential_file_is_read_lane_by_lane`:合成 16 端口 4 lane 文件,lane 0 / 3 经 `import_diff_network` 与经 `ChannelModel.from_touchstone`
  都与拆成 4 端口后分别读的结果逐位相等。schema / 表单里「8/12-port file」的说法改为任意 4N 端口。
- 验收:指纹 3597 / 3597 逐位相同;16 个示例期望输出不变;`vendor_check --strict --fail-on-skip` 9 个文件 8 verbatim + 1 adapted、无漂移。

---

## [0.17.2] — 2026-11-14 — 表外速率的 BER:原文未覆盖,维持告警

- spec_sources#22 关闭「不加」:公开材料的 BER 表只列 4 / 8 / 12 / 16 / 24 / 32 GT/s,没有区间,28 GT/s 也不是 UCIe 1.x 的速率。
- 告警与报表措辞:表外速率的 BER 告警说明「不是 UCIe 的数据速率之一」并指向 spec_sources#22;Markdown Targets 表的注由「rate in no tier」改为
  「not one of UCIe's data rates」。判定不变(仍退回 1e-27),指纹逐位不变。ROADMAP P1 #4 删去(没有可做的了),结论记进 `cairn/spec-sources.md`。

---

## [0.17.1] — 2026-11-14 — 表外速率的 BER 退回也告警

- spec_sources 验收 issue #2 时指出:表外速率退回 1e-27 时查表层不告警。核对发现 28 GT/s 的漏洞:它在眼宽区间 `@24-32` 里,原有的告警(只看眼宽)不响,
  BER 却不在任何 `<package>.raw_ber_target@<rate>` 分档里,悄悄按 1e-27 判(两边 24 / 32 GT/s 都是 1e-15)。
- `engine.statistical.off_table_ber` / `off_table_targets`:BER 退回不分档条目、而该封装有 BER 分档时为真(配置自己写 `target.ber` 不算)。
  告警按 速率 × 封装 各一次,眼宽与 BER 两部分合在一条里;报表 `targets.ber.off_table`(此前只有眼宽有这个标志),Markdown 的 Targets 表注明。
- 不动数:指纹 3597 / 3597 逐位不变;bundled 配置都在 32 GT/s。28 GT/s 该取多少留在 ROADMAP P1 #4(要 spec_sources 的区间条目)。

---

## [0.17.0] — 2026-11-14 — issue #2 的四个判定点

- **眼罩口径(第 1 点,不动数)**:保留含抖动的眼对眼罩的比法,标明比规范严 —— UCIe 的眼罩判信道自己的眼(无噪、无抖的行为级 TX/RX)。
  `report.MASK_CRITERION` 进报表 JSON 的 `mask_criterion`、Markdown Targets 节表下一句、GUI 判定卡。
- **原始 BER 按 封装 × 速率 查表(第 2 点,numbers-move)**:`spec._raw_ber_tiers` 把 `ucie.raw_ber_by_rate` 展开成 12 条 `<package>.raw_ber_target@<rate>`
  (每条是对共享表的 `ref`),走原有分档查表:标准封装 12 GT/s 起、先进封装 16 GT/s 起 1e-15,其余与表外速率 1e-27。32 GT/s 的 bundled 配置全部改在 1e-15 下判:
  x1 +0.091 → +0.205、x16 模块 +0.066 → +0.175、x16 repair +0.028 → +0.144、x64 spare +0.093 → +0.195,四个都什么都不翻;x5 耦合 −0.121 → −0.010(0.643 UI),
  现在被 8 个估计翻。模型 reach 35 → 50 mm(对表 25 mm 2.00×,压在 2× 判据边上)。示例 11 的抖动缩放延到 g = 2.0(σ* 400.6 → 586.0 fs)。
  物理测试里以 1e-27 为对象的在配置里钉 `target.ber: 1e-27`;图轴标签不再写死 1e-27。指纹 974 / 3597 个值动了(统计眼、BER、采样相位及随相位的游标 / 时域样本)。
- **发送摆幅(第 3 点,不动数)**:0.4 V 是原文的下限(强烈建议上限 < 0.85 V);保留为 bundled 配置与 schema 的默认 —— 最坏情况判定。只改注释与文档。
- **quarter-rate 时钟(第 4 点,不动数)**:`forwarded_qdr` 的方案本身有公开出处(`ucie.forwarded_clock` 的 note:24 / 32 GT/s 可取 rate/4,4 路交织),写进 schema 注释、示例 15、
  `cairn/forwarded-clock.md`;建模细节仍是 source: model,默认仍 DDR。`LinkConfig.forwarded_clock_hz` 对 QDR 给 rate/4(此前一律 rate/2;只有报表读它),
  新增 `clock_scheme_label`;报表 JSON 加 `clock_scheme`,Markdown、GUI 与示例 00 打印「GHz DDR / QDR」。

---

## [0.16.1] — 2026-11-14 — 重新 pin spec_sources:15 / 16 条改 source: spec(只换标签,指纹逐位不变;issue #2)

- 三个 vendored 文件(`reader.py`、`data/ucie.yaml`、`legacy_keys/d2d_link.yaml`)重新拷自 spec_sources@`bbc0ccb49de4e0071e0bc21ea6bbe73fd92e1428`,CI vendor-drift 的检出同步。
  spec_sources 对照公开原文(Hot Chips 2023 UCIe 教程、UCIe 1.0 白皮书)核实:本库读的 16 条里 15 条 survey → spec(带原句与页码),值与单位一条没动;
  `standard.lane_repair` 仍是 survey。眼宽 0.65 UI(24–32 GT/s)属实(教程 slide 61)。共享表新增 `ucie.raw_ber_by_rate`、`ucie.advanced.spare_lanes_per_32`,本库暂不读。
- 报表、示例、GUI 打印的出处标签从 survey 变 spec。GUI:`state.source_of` 改取表条目自己的标签(此前对目标与 bump 间距写死 survey),来源计数与图例加 spec chip,
  判定卡的旁注改为"targets resolve to the UCIe table"。
- 测试:11 条把 survey 当期望的断言改成 spec;`grep -c "source: survey"` = 1。
- 示例:02 / 07 / 09 的「survey reach」改成「table reach」,02 首行打印条目的 section(页码)而不是整段 cite;16 个期望输出里 7 个只变了标签与这几处措辞。
- 文档:UCIe 规范下载许可禁止把规范交给 AI —— AGENTS 铁律 5、CONTRIBUTING、`cairn/spec-sources.md` 写明本库不收规范原文,核实只在 spec_sources 做;
  ROADMAP P1 #1 改成 issue #2 留下的四个判定点(眼罩口径、32 GT/s 原始 BER、发送摆幅、quarter-rate 时钟)。
- 验收:指纹 3597 / 3597 逐位相同;`vendor_check --strict --fail-on-skip` 9 个文件 8 verbatim + 1 adapted、无漂移。

---

## [0.16.0] — 2026-11-13 — UCIe 表迁到共享库 spec_sources(只搬家,指纹逐位不变;issue #1)

- `src/d2d_link/data/spec/ucie_survey.yaml` 删除;16 条改从共享库 spec_sources 读:`reader.py`、`data/ucie.yaml`(键 `ucie.*`)、`legacy_keys/d2d_link.yaml`
  原样 vendor 到 `src/d2d_link/vendor/spec_sources/`,pin `d7b4d1eb510617d69784622c593c8ed31ab32b8b`(spec_sources main,PR #1 的合并提交);`__init__.py` 是本库自己的。
- `d2d_link.spec` 是垫片:`SURVEY_FILE` 指向 vendored 的 `ucie.yaml`,`_table()` 按 `legacy_keys("d2d_link")` 把共享条目挂回旧的裸键名(原表顺序),
  构造本库自己的 `SpecNumber`(spec_sources 的 `quote` / `section` 缺省 None,这里转成 "")。`survey`、`survey_tiered`(含 `@24-32` 区间档)、报告里的键名照旧。
  `model_presets.yaml`(30 条 `source: model`)不动。
- 唯一字段变化:`rx_eye_width_ui@24-32` 的 note 里「改 source: spec 或删去」改为「改成 spec 标签或删去」(spec_sources 的铁律 5:说明里不写「标签词 + 冒号」);代码不打印 note。
- 工具:`vendor_check` 也扫 `*.yaml`,`_strip_header` 只去两行归属头(此前去掉所有开头的 `# ` 行,YAML 正文第一行的注释被一起去掉、报 DRIFT);
  `example_drift.spec_values` 读 vendored 的表。CI vendor-drift 加 spec_sources@d7b4d1e 的检出;package-data 加 vendor 的两个 glob。
- 测试:垫片的键就是旧键名且逐条与共享表相同、`audit_tags` 为空、`_strip_header` 只去两行、头部测试也扫 YAML。文档里的旧路径全部改到 vendored 的表。
- 验收:指纹 3597 / 3597 逐位相同;`vendor_check --strict --fail-on-skip` 9 个文件 8 verbatim + 1 adapted(halo/response.py,迁移前就是)、无漂移。

---

## [0.15.8] — 2026-11-06 — QDR 4 相发生器自身的抖动(新能力;bundled 数字不变)

- `clocking.qdr_phase_rj_s`(source: model,需 forwarded_qdr):每个采样边沿的白抖动,加在内插之后、经跟踪器(与树抖动同口径);
  `JitterBudget.phase_gen_s`,报表抖动表一行,敏感性旋钮与归因的「抖动关」都含它,GUI 表单一格。
- 示例 15:x1 QDR 加 100 / 200 fs → 残余 334.2 → 348.8 / 389.4 fs、眼宽 0.729 → 0.720 / 0.694 UI。闭式与合成 235.7 / 235.5 fs(新测试)。
- 指纹新增合成用例 `qdr_phase_rj`;已有值逐位相同。

---

## [0.15.7] — 2026-11-06 — 训练眼监视器的统计误差(新能力;bundled 数字不变)

- `rx.training_dwell_symbols`(眼监视器每相位数的符号数)与 `rx.training_sigmas`(默认 3):边沿交点的误差 1/(√(Np)·ln10·|d log10 BER/dx|),
  中心取两边平方和根的一半(`StatisticalEngine.centring_sigma_ui`);lane 在 k σ 处向较近的边判。`extras["training_sigma_ui"]`。GUI 表单加两格。
- 示例 09:x1 在 1e-6 时 N = 1e7 → σ 0.00061 UI、眼宽 0.7028(精确边沿 0.7064);N = 1e9 → σ 0.00006 UI。新测试:σ ∝ 1/√N、移位 = 3σ、校验。
- ROADMAP P3 #3 改写。指纹逐位相同(默认不驻留)。

---

## [0.15.6] — 2026-11-06 — 第六次体检低项(bundled 数字不变)

- `lanes.reverse_adjacent` 只收边缘 lane(0 或 count + spare − 1):中间 lane 会算出一位外三条线。
- QDR 只要有偏移(DCD 或 I/Q 偏差)就用四相顺序;q = 0 时不再退回 DDR 的奇偶交替(只影响时域的符号顺序)。
- `spur_terms`:QDR 下每条 Tx 杂散的边沿采样镜像(fs/2 − f 处、sin²(πf/fs) 倍,经树、本地 PLL 与跟踪器);Wu19 剖面 +20 dB 时闭式 1057.3 对合成 1055.8–1058.5 fs。
- `statistical.off_table_rate`:报表的 `targets.eye_width_ui.off_table` 与 Markdown 注记(GUI 用同一份报表);包级条目不算表外。
- 综述表读入时就拒绝重叠区间(`spec.check_ranges`)。新测试:20 GT/s 回退告警与报表标记、重叠区间、边缘 lane、QDR 四相与杂散镜像、冒烟标志进子进程。
- ROADMAP P2 #4 清空删除。指纹 3452 值逐位相同,示例 08 / 15 不变。

---

## [0.15.5] — 2026-11-06 — 第六次体检中等项:归因与文件直通(bundled 数字不变)

- `report.switched_off`:「抖动关」也把 `qdr_quadrature_ui` 置 0(此前 x1 QDR q = 0.06 时约 0.06 UI 不归任何原因)。
- `run_link`:按 lane 读 Touchstone 文件时,行为级串扰(`xtalk: fext` / `coupled`)也给直通乘 cos 因子,与代表性线组路径一致
  (此前合成 3 lane 文件上中间 lane 0.6508 对 0.6330 UI);`xtalk: touchstone` 时线数为 (0, 0),不变。
- 两个新测试。指纹 3452 值逐位相同。

---

## [0.15.4] — 2026-11-06 — 指纹覆盖新路径(只加值,不动已有的)

- `tools/fingerprint.py` 的合成用例加三个:`qdr_dcd_skew`(forwarded_qdr + DCD + I/Q 偏差,两个引擎)、`next_free_phase`(3 lane、反向邻居、自由相位取最差)、
  `touchstone_per_lane`(临时目录里写一个三条 lane 损耗不同、−20 dB 耦合的 6 端口文件,3 lane 模块按 lane 读;没有 scikit-rf 时跳过)。
  3194 → 3452 值,已有的逐位不变;两次记录逐位相同。此后 0.14.4 / 0.14.9 / 0.15.x 的路径一动,CI 的指纹作业就红(第六次体检,中)。

---

## [0.15.3] — 2026-11-06 — CI:每个推送一个并发组(不动代码与数字)

- `ci.yml` 的并发组对推送带上 `github.sha`:`cancel-in-progress: false` 只保住运行中的,并发组每组只留一个排队运行,新推送会顶掉它
  (32f1371 的运行就这样 0 个作业被取消,第六次体检)。PR 仍按 ref 共组、取消被取代的运行。

---

## [0.15.2] — 2026-11-06 — 平坦接收前端进敏感性(bundled 数字不变)

- `report.sensitivity_knobs`:配置不写 `rx.bw_hz` 时加一项 `rx_bw_hz (flat)`(source: model),低侧是 2 f_N(32 GT/s 时 32 GHz)的一阶极点、噪声留在采样点,
  高侧就是名义的平坦前端(不重跑)。旋钮可带 `sides` 给定两侧的值。JSON 导出里名义值写成 Infinity(Python 能读回,严格解析器不行)。
- 示例 13:x16 repair 被它翻(−0.014),x1 / x16 模块 / x64 spare 在 32 GHz 时 +0.037 / +0.021 / +0.075,x5 −0.207。测试钉住 x1 的这一项。
- 第六次体检(f1c8fbe,只出报告):文档过期处已改,余项进 ROADMAP P2 #4。

---

## [0.15.1] — 2026-11-06 — QDR 边沿采样的混叠(只动 forwarded_qdr 的数)

- 边沿 2 UI 一个、其间线性内插,在 UI 网格上是「隔一个保留、其余取均值」:基带 cos²(πf/fs)(0.15.0 是连续时间的 sinc²)加同权重的镜像 fs/2 − f。
  闭式新项 `JitterBudget.edge_alias_s`(时钟路径的 Tx PLL、白、漫游噪声在镜像频率上,经同一 |G|² 与跟踪器,按功率加);合成在时钟路径上真做抽取与内插。
  x1:闭式 334.2 对合成 334.4 fs(新测试,2 % 内)。报表的抖动预算多一行。
- 示例 15:x1 QDR 泄漏 151.1 → 156.1 fs、加混叠 151.8 fs、残余 292.5 → 334.2 fs、眼宽 0.755 → 0.729 UI(DDR 0.709);x16 模块 331.6 fs、眼不变。
  0.15.0 的「+0.046 UI」有一半多是没算混叠。DDR 指纹逐位相同。

---

## [0.15.0] — 2026-11-05 — 四分之一速率前向时钟(新能力;bundled 数字不变)

- `clocking.scheme: forwarded_qdr` 与 `clocking.qdr_quadrature_ui`(4 相发生器的 I/Q 偏差,source: model)。`ForwardedClock.h_edges`:边沿间线性内插的相位传递 sinc²(2f/fs),
  进 `g_clock`、时钟路径合成、杂散项与 Tx DCD 泄漏;`ForwardedClock.sampling_offsets_ui`:DDR 两相 / QDR 四相偏移,统计引擎的采样相位与时域引擎的逐符号偏移都用它。
- 新示例 `15_quarter_rate_clock.py`:x1 泄漏 223.4 → 151.1 fs、眼宽 0.709 → 0.755 UI;x16 模块不变;I/Q 偏差按宽度收费(0.02 UI → 0.019 UI)。
  **边沿采样的混叠没有建模**,改善可能偏乐观(cairn/forwarded-clock.md 的坑、ROADMAP P3 #2)。
- 测试:QDR + DCD + I/Q 偏差下两个引擎 2× 内(铁律 3);偏移、sinc² 取值、校验。GUI 表单加 `forwarded_qdr` 与 I/Q 偏差一格。指纹 3194 值逐位相同。

---

## [0.14.9] — 2026-11-05 — NEXT 反向 lane 相位取最差(bundled 数字不变)

- `lanes.reverse_phase_ui` 默认 None:回程模块的时钟与本模块没有固定相位,每个边缘 lane 在 `REVERSE_PHASES`(8 个,1/8 UI 一步)上各跑一次、按余量取最差,
  选中的相位记在 `extras["reverse_phase_ui"]`,时域引擎用同一个;给定数值仍是固定相位(此前默认 0.0)。GUI 表单的这一格可留空。
- 示例 08:边缘 lane 眼宽随相位 0.6132..0.6140 / 0.6465..0.6476 UI —— 相位几乎不起作用;lane 4 0.647 → 0.646(最差在 0.5 UI)。指纹逐位相同(bundled 配置没有反向 lane)。
- ROADMAP P3 #1 改写:剩回程时钟漂移未建模。

---

## [0.14.8] — 2026-11-05 — CI 冒烟提速(不动数字)

- `tools/run_examples.py --smoke` 给子进程设 `D2D_LINK_SMOKE=1`(`examples/_common.py::SMOKE`):示例 13 只跑 x1 与 x16 repair 的敏感性、示例 14 只跑前三个杠杆
  —— 它们的开销不在 n_symbols 上,原来冒烟时跑全量(13 约 9 分钟、14 约 2 分钟,CI examples 作业 25 分钟)。冒烟下 13 / 14 共约 55 s。
  全尺寸输出与期望输出不变(标志为 0 时走原路径);examples-full 仍逐字比对。

---

## [0.14.7] — 2026-11-05 — 第五次体检余项:线数与 API(眼不动;插损列与示例 08 的 NEXT 边缘 lane 动)

- `coupled_lines`:`lanes.reverse_adjacent` 边缘外的回程 lane 算一位的耦合线(示例 08 加 NEXT 的边缘 lane 0.615 → 0.613、0.650 → 0.647 UI)。
- `LinkResponse.with_through`:`channel` 带上 cos(插损列是耦合环境里的线:示例 07 的 32 GT/s −2.75 → −2.88 dB,8 GT/s −1.24 → −1.25),`grid_top_response` 按新 H 重算。
- 敏感性旋钮与归因原因按物理线数(`count + spare_count`)判断有无串扰;单 lane 入口在多 lane 行为级串扰配置上不给响应时告警(`warn_base_response`)。
- 指纹 26 / 3194 值变,全是 x16 模块与 x5 的 `insertion_loss_nyquist_db` 与 `grid_top_response`;眼高、眼宽、BER 一个没动。ROADMAP P2 #4(第五次体检余项)清空删除。

---

## [0.14.6] — 2026-11-05 — 第五次体检余项:测试与示例(不动数字)

- 示例 11:曲线加 g = 1.5(497 fs);第 4 节在组合全过时取「数据路径加大到 1.08 σ\*」「漫游加大到 1.15 σ\*」两个单源设计,四点与曲线差 ≤ 0.0007 UI。
  第 2 节在 bundled 已在 σ\* 内时改说余量(最大单杠杆把余量扩到 284 fs)。
- 示例 13:「flipped by」与「closest to flipping」(按 |余量|,只列不翻的侧)分开;名义行写明是各 lane 的最小眼。示例 14:失败的杠杆不进 `max`、+3 dB 用判定而不是余量符号、少跑一次。
- 测试:去重键里的线数(4 lane width_degrade 失效 0:同攻击方、不同线数)、`touchstone` 下 `coupled_lines` 为 (0, 0)。
- README 示例表列头改为 0.14.x;ROADMAP 编号不重排(旧编号被引用),P3 的 4 / 5 按序。

---

## [0.14.5] — 2026-11-05 — 眼宽分档改为速率区间(bundled 数字不变)

- 综述表的 `rx_eye_width_ui@24` / `@32` 合成一条 `rx_eye_width_ui@24-32`(转述原文就是"24 到 32 GT/s"),`grep -c "source: survey"` 17 → 16。
  `spec.survey_tiered` 在每个速率层先找精确档、再找闭区间档 `@<lo>-<hi>`,重叠区间报错。0.14.0–0.14.4 时 28 GT/s 落回 0.75 UI(第五次体检,中)。
- 表外速率又不在任何区间里(20、40 GT/s)时,`resolved_targets` 退回不分档的那条并告警一次。
- 报表 / GUI 的目标键显示 `rx_eye_width_ui@24-32`。新测试覆盖 24 / 28 / 32 / 16 / 40 GT/s、精确档压过区间、重叠报错 —— 也补上了「@24 档无套件覆盖」。

---

## [0.14.4] — 2026-11-05 — Touchstone 文件按 lane 读直通(bundled 数字不变)

- 单端多端口文件的 lane 数等于模块物理线数时,`run_link` 给每条物理 lane 读它自己的直通与邻线(`engine/lanes.py::file_per_lane`、
  `channel/touchstone_se.py::file_lanes` 从 `.sNp` 扩展名读端口数);其他 lane 数仍是代表性线组,全部读 `channel.lane`。去重键带上物理 lane。
- 示例 08:文件路径与解析路径 0.21 → 0.02 mV(中间 lane 曾读边缘 lane 的直通)。指纹 3194 值逐位相同(bundled 配置不走文件)。
- 第五次体检(bd3bc94,只出报告):文档里的过期数已改,余项进 ROADMAP P2 #4。

---

## [0.14.3] — 2026-11-05 — x16 repair 的余量拆解(不动数字)

- 新示例 `14_repair_margin.py`:x16 repair 的残余按来源拆(Tx PLL 经树泄漏 223.4 fs = 37 % 功率,数据路径 200、时钟路径 184、树 100 fs;另有 1.95 ps 的 PI 箱),
  再逐个杠杆给余量、+3 dB 时的余量和二分出的 PLL 剖面容限:bundled +1.5 dB;PI 1/32 UI +3.4、1/64 UI +4.1;数据路径白抖 100 fs +3.0;树 15 ps +4.1、0 ps > 12;
  本地 PLL(同 x16)+4.9;跟踪器 5 MHz 不动。
- 示例 11 文档串的目标改成 0.65 UI 分档。

---

## [0.14.2] — 2026-11-05 — 敏感性数字有了出处(不动数字)

- 新示例 `13_sensitivity.py`:五个 bundled 配置的 `report.sensitivity` 全表、每个配置最近翻转的三个侧、汇总;进程池并行(四核约 6 分钟)。
  期望输出受 `example_drift` 的 accept 闸门守,文档里的敏感性数字从此有出处(第四次体检:没有任何测试或期望输出产出它们)。
- `tests/test_attribution.py::test_x1_sensitivity_numbers_the_docs_quote`:x1 名义 +0.091、不翻、最近的两侧(目标 0.70 UI +0.013、PLL +3 dB +0.029),约 15 s。
- 新发现:**x16 repair(+0.028)被发端 PLL 剖面 +3 dB 翻成不过(−0.034)**,目标 0.70 UI 也翻(−0.045),数据路径白抖 +20 % 只剩 +0.005 —— ROADMAP P1 #1。
- 示例 12 的文档串改成 0.14 的判定。ROADMAP P2 #4(第四次体检余项)清空删除。

---

## [0.14.1] — 2026-11-05 — FEXT 受害方直通的 cos(2πfτ)(数字会变,判定不变)

### 修正(第四次体检余项)
- 行为级串扰(`fext` / `coupled`)的两模图景给邻 lane 的信号留 j·sin(2πfτ),此前受害方自己的直通却仍是 H;现在乘 cos(2πfτ),每条一位 / 两位以内的物理线一个
  (`channel/model.py::through_factor`、`lane_response`、`LinkResponse.with_through`;`engine/lanes.py::coupled_lines`)。失效 lane 与闲置 spare 也算线;单 lane、`none`、`touchstone` 不变。
- 数字:指纹 3194 值中 180 变,只在 x16 模块与 x5 耦合。x5 中间 lane 0.5753 → 0.5715 UI(lane 1 0.6196 → 0.5974:受害方脉冲劈成相隔 2τ = 0.074 UI 的两半,
  吃掉原本不受串扰限制的右边沿);x16 模块最差 lane 0.6928 → 0.6927;示例 05 的 x64 + FEXT 0.599 → 0.601、−20 dB 0.591 → 0.590;07 的 32 GT/s 0.575 → 0.572;
  11 的 σ* 401.5 → 400.6 fs;12 的 x5 缺口 0.312 → 0.316(串扰 45 → 48 %);06 的 x3 中间 lane 比 0.96 → 0.91。判定一个没变。x5 敏感性 −0.115 → −0.121。
- 示例 08 的合成 6 端口文件按各 lane 的线数写直通;读法对每个 lane 用同一条直通,所以中间 lane 差 0.21 mV(其余 0.02 mV),ROADMAP P2 #3 记下。

### 只出报告
- 接收前端带宽对 0.14.0 判定(1cbd9cf):翻转带宽 x16 repair 40.5–40.75、x16 模块 25.75–26、x1 23.25–23.5、x64 spare 14.7–14.9 GHz(ROADMAP P2 #2)。

---

## [0.14.0] — 2026-11-05 — 眼宽目标按速率分档:24 / 32 GT/s 0.65 UI(判定翻转;数字会变)

### 改变(用户 2026-11-05 决定)
- 综述表加 `rx_eye_width_ui@24` / `@32` = 0.65 UI(source: survey,**未核实**):出自一篇 2025 年 UCIe 48/64 GT/s 分析论文对规范的转述
  ("4–16 GT/s 40 mV / 0.75 UI,24–32 GT/s 40 mV / 0.65 UI"),只读到检索摘要。4–16 GT/s 仍用 0.75 UI。`grep -c "source: survey"` 15 → 17。
- **判定**:x1 0.709 UI、x16 模块 0.693、x16 repair 0.668、x64 spare 0.710 由不过变**过**(眼宽裕度 +0.059 / +0.043 / +0.018 / +0.060 UI);
  x5 耦合 0.575 仍不过(−0.075)。眼本身(眼高、眼宽、BER)一个数没动,动的只是目标与判定。
- 示例:00 过;02 reach 35 mm(对综述 25 mm 1.40×);05 x16 过、x64 + FEXT 仍不过(0.599);07 标准 4–24 GT/s 过、32 不过;08 带状线过、微带不过 ——
  x5 的判定又成了布线假设;10 / 11 的 x1 与 x16 在扫过的每一点都过(x16 σ* 401.5 fs,余量 226 fs);12 只有 x5 与 x64 + FEXT 不过。
  示例 10 / 11 的结论句改成按数据说(过 / 不过两种情况都能打印)。
- 敏感性:x1 +0.091 什么都不翻;x16 模块 +0.066,只有目标 0.70 UI 翻;x5 −0.115 什么都不翻(最近介质 24 µm −0.052)。
- 文档:README 结论与示例行、ROADMAP P1 全部重写(判定悬在这个二手数上,原文是第一要务)、cairn spec-sources / forwarded-clock / crosstalk。

---

## [0.13.11] — 2026-11-05 — 时钟路径抖动的出处(不动数字)

### 新增
- 示例 12 说抖动占每个配置眼宽缺口的 51–100 %,而 bundled 配置里的数据 / 时钟路径白抖 200 fs、树 100 fs、路径漫游 200 fs、漫游拐角 1 MHz 无出处。
  检索(2026-11-05)没找到片上 D2D 路径在 32 GT/s 的公开实测值;五项作为 `source: model` 预设登记(两种封装,`grep -c "source: model"` 20 → 30),
  cite 写明检索结果与最近的参照(D2D PLL 周期抖动 160 fs RMS @ 12 GHz,Silicon Creations 2024;分立 LVCMOS 缓冲 < 100 fs RMS;
  Mo 等 OJ-SSCS 2021 的 16 nm CMOS 时钟分配实测,原文未读到)。值未改;新测试钉住配置里的值等于预设。
- **线索,未采用**:一篇 2025 年 UCIe 48/64 GT/s 分析论文转述 24–32 GT/s 眼宽要求为 0.65 UI(4–16 GT/s 0.75 UI)。二手、未核实;如属实 x1 / x16 模块会过、
  x5 不过。记在 ROADMAP P1 #1 与 spec-sources,待决定。

---

## [0.13.10] — 2026-11-05 — 第四次体检的工程余项(不动数字)

### 修正
- **指纹 CI 逐提交归属**(`tools/fingerprint_walk.py`):区间动了数字时,全无标记 → 红;全有标记 → 绿;混合 → 在每个提交上录指纹、与父提交比,
  没带 `(numbers-move` 却动了数的提交点名报红(此前区间里任一提交带标记就放行全区间)。实测 08472f7..ede7596:e7c5848 199 值、c2da811 1149 值(都带标记),
  其后三个无标记提交 0 值,通过。
- **分档查表优先级**:封装压过速率(`<pkg>.<key>@<rate>` → `<pkg>.<key>` → `<key>@<rate>` → `<key>`),理由写进 docstring 与 spec-sources,冲突情形进测试。
  GUI 速率栏的"首个失败速率"与示例 07 的图按各速率自己的目标(今天每档都一样)。
- **敏感性旋钮**:最近邻 ±3 dB 时第二邻钉在名义值;配置拒收的一侧(−2 dB 加 3 dB)记为 n/a,不再中止整轮;`pll_shift_db` 被配置设成非零时标 config;
  闭式总抖动 ±20 % 变不到 0.1 fs 的抖动旋钮不跑(x16 模块的 `clock_path_rj_s`);目标行的裕度按表头的 min(眼高, 眼宽) 算;GUI tornado 图例写明 dB 步长、
  拒收的一侧显示 n/a;`xtalk_second_db` 空值在 GUI 里标 model。
- **剖面**:`ClockProfile.rms_jitter_s` / `scaled_to_rms` 默认积到剖面最后一点(f0/2 文件不变,16 GHz 文件 188.2 → 228.1 fs);`pll_floor_variant` 核对剖面末点就是
  要换的底噪;`export_profile_to_nyquist.py --check` 在 CI 的 vendor-drift 作业里用钉住的 pll_simulator 重导两个 `_to16g` 文件比对。
- 小项:示例 08 改用库里的 `xtalk_response`(不再自带一份形状,输出不变);示例 10 的"G ≈ −1"限定为平坦树(20 GHz 树 |1 − G|² 2.94);NEXT 文档 4.8 → 4.7 dB。
- 指纹 3194 项逐位不变;13 个示例全部与期望一致。测试 +4。

---

## [0.13.9] — 2026-11-04 — `accept` 闸门:逐行配对,收窄豁免(不动数字)

### 修正(第四次体检)
- **版本号豁免**:两位小数的 0.xy 只在 10 ≤ xy ≤ 当前 minor + 1 且后面跟版本词(起 / 前 / 时 / 的 / 为止 / :)时才算版本;三位的 0.x.y 照旧。
  0.13.3 起任何不跟拉丁字母的 0.xyz 都算,README 示例 05 行的 0.693 从不被检查(全库 68 个当前数被豁免)。紧跟在"前 / 此前 / 原来"后的数算历史。
- **规范数豁免**:等于规范表值的文档数只在旁边有目标语境(目标 / 对 / 综述 / ≥ / vs / survey,或"0.75 UI target")时豁免;"reach 25 mm"在示例 02 的 reach 变了时会报。
- **逐行配对**:替换块里的旧行按文本骨架(数字与表格标记 `*` 屏蔽)、同位置相同的数字个数、位置远近找新行,不再按位置;行内数字同数则按位置配,
  不同数则对齐(difflib);配不上的数如果新输出里还印着(行标签、设定值)就不算"动了"。
- 实测(0.13.6 的 FEXT 转换,同一份文档):旧闸门 86 条(49 处),新闸门 92 条(40 处)—— 更严(不再漏当前数),剩下主要是示例 10 / 11 的设计轴标签与数值巧合。
- 测试 +2:0.693 与 reach 25 mm 会报、"对综述 25 mm"不报;表格插行后按行配对。

---

## [0.13.8] — 2026-11-04 — 眼宽归因(不动数字)

### 新增
- `report.attribution(cfg)` / `attribution_markdown`、`tools/budget_report.py --attribution`:把最差 lane 的眼宽缺口按 串扰 / 抖动 / PI 步长 拆,
  每项关掉(`report.switched_off`)跑全部 2^k 组合,份额取 Shapley 值(对关掉顺序平均,相加正好是缺口)。示例 12 用它跑全部 bundled 配置与示例 05 的 x64 + FEXT。
- 结果:抖动是每个配置最大的一份(x1 100 %、x16 模块 73 %、x16 repair / x64 spare 77 %、x5 51 %);串扰 x16 模块 22 %、x5 45 %、x64 + FEXT 31 %;
  PI 步长(1/16 UI deskew)x16 repair / x64 spare 23 %。单关抖动除 x5 外都过;x64 spare 单关 PI 步长也过(0.765 UI);x5 单关哪项都不过。
- 测试:Shapley 的交互均分与求和、归因开关与缺口闭合。

---

## [0.13.7] — 2026-11-04 — bundled 配置读 16 GHz 剖面(数字末位变)

### 改变
- 五个 bundled 配置的 `pll_profile` / `local_pll_profile` 改指 `_to16g` 文件(pll_simulator 同一模型算到 16 GHz,0.13.4):`profile_above` 对它们不再起作用。
- 指纹 3194 项中 1149 变,全在末位:眼宽最大变 7.7e-6 UI(x16 模块)、眼高 3.5e-7 V;打印出来的数只动了 0.1 fs / 0.0001 UI 一级
  (x16 总抖动 331.6 → 331.5 fs,示例 06 漫游点 0.77 → 0.78)。判定全部不变。
- 示例 10 显式用 f0/2 文件(两个 PLL 都是)保留读法对照,输出不变;新测试守每个 bundled 剖面覆盖到 fs/2。

---

## [0.13.6] — 2026-11-04 — 段 16:FEXT 形状(数字会变,判定不变)

### 修正(第三次体检,ROADMAP P1 #4)
- **远端串扰形状**:X/H = j·sin(2πfτ)(弱耦合对偶 / 奇模延时差 2τ,相对平均延时的直通路径),τ 由 Nyquist 处的配置 / 估计电平定;2πfτ ≪ 1 时就是耦合线一阶
  j2πfτ(攻击方的导数),永不超过 1。此前 k√2·u/(1+u) 在 Nyquist 以下高 3 dB、以上饱和。`coupled` 估计的 Nyquist 电平同理取 sin(不再线性 + −3 dB 上限):−18.6 → −18.7 dB。
- 后果是**眼高涨、眼宽跌**(导数在对齐攻击方的脉冲峰附近为零、在边沿最大):x5 中间 lane 137.8 / 0.590 → 193.3 mV / 0.575 UI;x16 模块最差 lane
  216.2 / 0.712(lane 5)→ 226.3 / 0.693(lane 4),串扰费 23.2 mV / 0.022 UI → 2.2 mV / 0.041 UI;x64 spare 最小眼宽 0.670 → 0.599 UI。判定全部不变(FAIL)。
- 指纹 3194 项中 199 变(x16 模块 115、x5 耦合 84;其余 bundled 配置无 FEXT)。

### 示例
- 05 / 06 / 07 / 08 / 09 / 10 / 11 重跑接受。07 标准封装仍 4–16 GT/s 过、24 起不过(24 GT/s 220.5 mV / 0.684 UI)。08 合成 6 端口文件改用同一形状(否则与解析路径差 28.9 mV)。
- **示例 11 改了取曲线的办法**:新形状下模块即使数据路径白抖为 0 也到不了 0.75 UI,改为把所有抖动源一起按 g 缩放;σ* 268.7 → 233.9 fs,组合 24 中 16 → 7 过。
- 敏感性重跑:x16 模块名义 −0.076,眼宽目标 0.70 也不翻了(−0.010),什么都不翻;x5 −0.233;x1 不变。

### 测试
- 新增两模态形状的测试;改:耦合长度线性改为 asin 线性、0 dB 上限、x5 收敛钉 0.590 → 0.575、强串扰两引擎测试 30 万 → 40 万符号(边缘 lane 误码 39 / 37 → 够 40)。

---

## [0.13.5] — 2026-11-04 — 眼罩目标分档查表(不动数字)

### 新增
- `spec.survey_tiered` / `spec.tier_keys`:目标按 `<package>.<key>@<rate>` → `<key>@<rate>` → `<package>.<key>` → `<key>` 查表;
  `engine.statistical.target_keys(cfg)` 给出每个目标由哪个表 key 答话(或 `config`)。
- 报表 Targets 表多一列 table key;GUI 的未核实输入卡按这个 key 取出处(以前按子串猜)。
- 没有新增条目:综述的眼罩不带速率与封装,不复制同一个未核实的数凑表;原文到了按档加条目即可。新测试守查表顺序。

---

## [0.13.4] — 2026-11-04 — PLL 剖面算到 16 GHz(不动数字)

### 新增
- `tools/export_profile_to_nyquist.py`:用 pll_simulator 的线性模型在 100 Hz..16 GHz(链路 Nyquist)上直接分析预设,按剖面格式写出(上游导出器按格式止于 f0/2、拒绝外推)。
- 随库 `bench_markulic16_sspll_40m_10p24g_to16g.yaml`、`bench_wu19_spll_frac_52m_6p253g_to16g.yaml`(pllsim 0.9.6 @ 00e48a2f)。

### 发现
- 两个模型在 1 GHz 以上都平在 VCO 底噪(−145.00 / −154.00 dBc/Hz,其余各项 < −175):`profile_above: floor` 就是模型。读 16 GHz 文件时两种口径一样,
  x1 泄漏 223.42 fs(f0/2 文件 + floor 223.43)、总 365.52 fs、眼宽 0.7091 UI;x16 模块总 331.54 对 331.56 fs。新测试守这条等价。
- bundled 配置仍用 f0/2 文件(换过去只差 0.01 fs 量级);ROADMAP P1 #3 的口径问题关闭,剩下底噪数值未核实(pllsim 预设参数 `pn_floor_dbchz`)。

---

## [0.13.3] — 2026-11-04 — 敏感性与第三次体检余项(bundled 指纹不变;示例 08 的 NEXT 数字变)

### 修正
- **NEXT 系数**:K_b = κ(1 + ε_eff/ε_r)/4(带状线 κ/2),与远端估计同一对耦合 L_m/L = κ、C_m/C = κ ε_eff/ε_r;0.8.0 起的 κ/4 只算了一种,微带少 4.8 dB。
  标准封装 25 mm −36.0 → −31.2 dB,峰值 3.3 → 5.6 mV;示例 08 边缘 lane 眼宽 0.661 → 0.645 UI。bundled 配置不开 NEXT,指纹 3194 项逐位不变。
- **第二邻串扰偏移 −12 dB** 进 `model_presets.yaml`(`xtalk_second_offset_db`,source: model),`grep -c "source: model"` 18 → 20。
- **敏感性旋钮**:dB 值与 PLL 剖面平移按 ±3 dB(不再 ±20 %,−30 dB 的 ±20 % 是幅度 2×);新增 `xtalk_second_db`、固定 NEXT、配置里的抖动(数据 / 时钟路径白抖与漫游、
  树、PLL 白抖)与 `pll_shift_db` / `local_pll_shift_db`。
- `example_drift accept`:标了旧版本("0.12 的 …"、"0.13.2 前 …")的数、版本号本身、等于规范表数(0.75 UI)的数不再算过期引用;段 15 的转换 106 → 28 条。
- `run_examples`:只有 `No module named 'matplotlib' / 'skrf'` 算 skip,已装包内部的 ImportError 算失败。

### 发现
- 敏感性重跑:x1 与 x16 模块**只有眼宽目标 0.75 UI 翻转**(0.70 UI 过);±20 % 的每条估计和抖动、±3 dB 的剖面都不翻。x5 耦合什么都不翻。

---

## [0.13.2] — 2026-11-04 — x16 模块的抖动预算(不动数字)

### 新增
- **示例 11 `11_module_jitter_budget.py`**:统计引擎把残余当一个高斯 σ,所以最差 lane 眼宽是 σ 的单值函数。x16 模块 σ* = 268.7 fs(0.75 UI),今天 331.6 fs。
  闭式列各杠杆:数据路径白抖 200 → 100 fs 282.7 fs、跟踪器 2 → 10 MHz 296.3、PLL 底噪 −155 296.5、去掉漫游 298.0、本地 PLL 0.1 / 10 MHz 327.1 / 334.8;
  没有单个杠杆够,组合 24 中 16 过;四个全模块运行与预测一致(曲线范围内误差 0.0000 UI —— 按构造如此,验证的是闭式与引擎的账目)。
- `examples/_common.py::pll_floor_variant`:示例 10 / 11 共用的底噪变体(示例 10 输出逐字不变)。

---

## [0.13.1] — 2026-11-04 — 时钟树设计扫描(不动数字)

### 新增
- **示例 10 `10_clock_tree_design.py`**:树延时 0–40 ps × 树带宽(平坦 / 40 / 20 / 10 GHz)× 发端 PLL 白底(−145 / −150 / −155 dBc/Hz)× 剖面口径
  (`profile_above` floor / zero),给出过的边界和一张图。底噪变体写到临时目录,经 `clocking.pll_profile` 读(铁律 1);模型与 bundled 配置不动,指纹不变。
- 边界:x1(20 GHz 树、floor 口径)过的最长树 −145 → 2.7 ps、−150 → 11.9 ps、−155 → ≥ 40 ps;zero 口径三档都 ≥ 40 ps。10 GHz 树在 −150 时 ≥ 40 ps,
  平坦树在 −155 时只到 9.0 ps。x16 模块的 1 MHz 本地 PLL 使泄漏与树延时无关(176.4 fs @ 0 与 30 ps);底噪 −155 时最差 lane 0.733 UI,仍不过。

---

## [0.13.0] — 2026-11-03 — 段 15:可信度 D(数字会变;bundled 配置全部 FAIL)

### 修正(会动结论,第三次体检 A1 / A2 / A4 / A5 / M2;用户定 A1、A2 取 (a))
- **PLL 剖面最后频点以上按底噪平延到 fs/2**(`clocking.profile_above: floor`,`zero` 复现 0.12):前向时钟积到边沿率的 Nyquist,共模泄漏 |1 − ρG|² 恰在被丢的
  5–16 GHz 最大。x1:泄漏 59 → 223 fs,总抖动 295 → 366 fs,眼宽 0.761 → 0.709 UI。**32 GT/s 的判定从此由时钟树决定**:5 mm 也只有 0.745 UI;理想树时信道 reach 仍是 25 mm。
- **有跟踪器时 deskew 步长就是 PI 步长**(`LinkConfig.pi_step_ui`;`lanes.deskew_with_tracker: ideal` 复现 0.12):x16 repair 0.7735 → 0.6682 UI、x64 spare 0.7923 → 0.7104 UI。
- **介质 Djordjevic–Sarkar 色散**(`channel.dielectric`,`constant` 复现 0.12;`loss_tangent_ref_hz` 10 GHz,source: model):与 9b 同类的因果修正,LC 到达前的脉冲 3e-3 → 6e-5 主光标;
  x1 σ_ISI 15.2 → 17.1 mV,眼高 −4.2 mV、眼宽 −0.008 UI。
- **Tx DCD 经 Re E(1 − ρG)(fs/2) 到达采样器**(`ForwardedClock.sampling_dcd_ui()`;0.12 当作完全抵消);bundled 不设,无影响。
- **PI 量化箱方差精确**(两端节点带小数权重):x5 / x16 的 1/64 UI 箱方差多出的 11 % 去掉,眼宽 +0.0004 UI 量级。
- 有意不做:光标窗读满 512 UI(眼变 ≤ 0.18 mV / 1e-4 UI,模块运行 18 → 75 s)。

### 数字(最差 lane,眼高 mV / 眼宽 UI,0.12.6 → 0.13.0)
- x1 209.7 / 0.761 PASS → 204.1 / 0.709 **FAIL**;x16 repair 233.3 / 0.774 PASS → 224.9 / 0.668 **FAIL**;x64 spare 294.0 / 0.792 PASS → 293.1 / 0.710 **FAIL**;
  x16 模块 221.4 / 0.740 → 216.2 / 0.712;x5 耦合 165.3 / 0.629(lane 1)→ 137.8 / 0.590(lane 2)。指纹 3194 项中 1677 变。
- 示例:02 没有长度通过(新增理想树一行:25 mm / 1.00×);05 x16 与 x64 都不过,串扰费 23.2 mV / 0.022 UI;07 标准仍是 24 GT/s 起不过,先进 2 mm 六档全过(0.756 UI);
  08 带状线 0.717 UI;03 / 06 一致性比 0.77–1.50,全在 2× 内。示例 04 / 06 里"PI 步长 0"的点改为显式 `deskew_with_tracker: ideal`(否则 0 被读成 deskew 步长)。

### 测试
- 新增:介质因果与参考点匹配、deskew 作 PI 步长、Tx DCD 泄漏、求积方差 2e-3 内;改:reach 测试用理想树(说明见 docstring)、树泄漏测试分 zero / floor 两种口径
  (floor 时前向时钟**加倍**它跟不上的抖动)、钉旧数的统计 / GUI 测试。套件 255 过。

---

## [0.12.6] — 2026-11-03 — 段 14:第三次体检的工程修复(指纹逐位相同)

### 修复
- **每周深测下周一会红**:`test_engines_deep.py` 调好噪声后钉住相位(不钉时统计引擎移到 +0.22 UI,期望 3.4 个误码对门槛 15)。`slow` 标记与 docstring 的时长改对(1e9 符号 ~40 min)。
- **指纹 CI(铁律 6)**:放行条件改为推送带来的**每个**提交里有 `(numbers-move` 标记(只看 head 时,段 11 快进 main 红过;head 写了又会豁免更早未声明的变动);
  推送不再被 `cancel-in-progress` 取消(性能轮 III 的 run 被取消后没人比对);新分支首推与 force-push 跟 main 的 merge base 比,不再静默跳过,找不到 base 报错。
- **`example_drift accept` 拦截**:引用该示例的表格里还有旧值时拒绝写入(`--force` 越过);段 12 的 README "194.7 mV" 就是这样漏的。派生数检查进测试;比较短语识别 UI / mV / fs / ps。
- GUI:worker 死后的提交不再永远 queued(提交时遇到坏池就重建一次;每个死池只重建一次);坏的场景 yaml 在 Compare with 与场景栏都只报错不抛异常;速率编辑先校验再写、
  osr 由文件的速率与 osr 经 `with_data_rate` 算出(与编辑历史无关);This page 卡跟住运行中的任务;无活 lane 时 `worst` 报清楚的原因。
- 打包:`gui/assets/*.js` 进 package-data(非 editable 安装丢了键盘激活),测试守每个 asset 后缀。
- 文档:README 194.7 → 194.6、表头版本;CHANGELOG 0.12.4 的误引(≤ 2.2 mV、292.3 → 311.3);cairn/gui.md 三处过期(加更正说明);receiver.md 69.07 / 0.87;USAGE 重复行;错字。
  ROADMAP:已结的 P2 #1 移到边界,P1 #2 的前后矛盾改正。
- 测试 +9(GUI 6、drift 2、package asset 1),弱断言三处改实(`A and B or C`、`passes in (True, False)`、main() 的 shutdown)。

## [0.12.6 之前] — 段 13:结构性探针进测试(只加测试)

- `tests/test_structure.py`:对 `configs/` 下每个配置检查因果(LC 到达前一个 UI 的能量 < 0.6 % 主光标,今天最大 0.30 %;串扰脉冲同样)、无源(|H| ≤ 1、H(0) 实正)、
  网格顶残余响应 < 0.15(今天最大 0.076)、脉冲窗末尾 < 2e-3 主光标(防循环卷绕;今天 6.3e-4)、全部波特采样和 = 直流(1e-3 内)与光标窗和(1e-2 内)、
  ISI PMF 与抖动求积是概率测度且求积方差等于预算(3 % 内)。30 项 1.3 s。两个曾经活过所有一致性测试的模型错误(非因果走线、网格砖墙)各对应其中一条。

---

## [0.12.5] — 2026-11-03 — 性能轮 III(指纹逐位相同)

### 变更
- 一个浴盆要的所有 ISI 模型一次建(`StatisticalEngine.prefetch` → `isi_models`):各相位的亚 bin 核的分块在**一个**二维数组上建(行 = 所有相位的所有块,末宽 33),
  16 步的 Python 开销从每模型一次变成每批一次;眼边离网格那一步的 ~50 个节点模型也成批建。
- `read_cursors` 直接索引代替 `np.interp` 的二分搜索,脉冲峰值在 `LinkResponse` 里算一次(每次调用扫 16k 样本找峰值占了这个函数的大半)。
- `_shift_add` 第一份半权拷贝对零数组用赋值代替加法。
- cProfile 下 x16 模块 28.0 → 23.8 s(−15 %);空闲机器 x1 1.0 s、x5 耦合 13.9 s、x16 18.3 s(轮 II 后 1.3 / 13.6 / 19.3,机器噪声 ±10 %)。
  三处都是同一算术换批量 / 换索引:指纹 3194 项逐位相同。剩下的热点是每模型 45 次 `_shift_add`(6 s,Python 开销界)、块核相卷(3.6 s)、`log10_tail`(4 s)—— 再往下要 C 扩展或 numba,不做。
- 测试 +1(批量模型与单个逐位相同;直接索引与 `np.interp` 逐位相同)。

---

## [0.12.4] — 2026-11-03 — 段 12:波形网格顶频不随速率缩(示例 07 的低速档数字会变)

### 修正
- **速率扫描的低速档偏低是网格砖墙,不是 RC**:`config.with_data_rate(cfg, rate)` 改速率时缩放 `sim.osr`,网格顶 osr·f_N 保持(32 GT/s 配置的 512 GHz);
  示例 07、GUI `rate_sweep` 任务与标题句的速率控件都走它。先进 2 mm 4 GT/s:主光标 182.3 → 189.5 mV,眼 292.3 → 311.3 mV;8 GT/s +0.6 mV;标准 25 mm 低速档 ≤ 2.2 mV(更正:初稿写 ≤ 1.6 mV、眼 293 → 311,第三次体检对出)。
- `LinkResponse.grid_top_response`(|H_total(f_max)| / |H_total(0)|)进 `extras` 与报告 `link` 段(`grid_top_ghz` 一并);> 0.2 时 `link_response` 告警。
- ROADMAP P2 #1 改写:段 2 的"RDL 线 RC 主导、Z0 只是高频渐近"归因撤回,RC 的真实量级(H(0) 0.9615)记入;终端口径不改。
- 测试 +3(`with_data_rate`、网格顶测量与告警、GUI 速率编辑带 osr)。bundled 配置都在 32 GT/s,指纹 3100 项逐位相同,新增 94 个 `x.grid_top_response` 键。

---

## [0.12.3] — 2026-11-03 — 段 11:Touchstone 耦合项带外(bundled 指纹逐位相同)

### 修正
- `channel/touchstone_se.py`:单端多端口文件的耦合项在文件带边以上不再填 0,而是沿直通路径的衰减延拓(`model.extend_band_like`:X(f) = X(f_edge)·H(f)/H(f_edge))。
  有损耦合的合成 3 lane 文件(FEXT −20 / −30 dB × 线)截到 50 GHz:中间 lane 对全带文件从差 −3.5 mV / +0.010 UI 到 +0.1 mV / +0.005 UI;截到 100 GHz 差 +0.1 mV / +0.001 UI。
  按耦合项自身斜率延拓是 +0.006 UI,沿直通略好且有物理依据(耦合形状在带边饱和,衰减与直通共享)。ROADMAP P2 #3 相应改写。
- 文档引用数核对(9b 之后):`cairn/engines.md` 网格无关性一行标注 0.11 的数;其余历史数字都已带版本标注。
- 测试 +1(`test_touchstone_coupling_follows_the_through_path_past_the_band`)。bundled 配置没有 Touchstone 信道,指纹逐位相同。

---

## [0.12.2] — 2026-11-03 — 性能轮 II(指纹只差末位)

### 变更
- **亚 bin 光标的核分块构造**(`engine/statistical.py::small_kernel`):480 个 3 抽头核不再逐个 `np.convolve`(每次 6 µs 开销,占模块运行时间一半),
  而是切成 16 个一块、每块的核在二维数组上一次建成、再把块核卷到一起;单个 480 光标的核 1.12 → 0.48 ms。
- **先核后链**(`_assemble`):大光标的移位相加链从核出发,不再把 2400 bin 的链与 960 抽头的核做 2.3 M 次乘加的卷积。
- 数字:x1 每 lane 2.6 → 1.5 s;x5 耦合模块 48 → 15 s;x16 模块 50 → 23 s(cProfile 下量;空闲机器见 LOG)。
  两处都是同一组因子换了结合顺序:指纹 `fp_10` → `fp_11` 3100 项中 134 变(93 项是浴盆 / 光标数组的摘要),数值最大相对差 6.5e-14(`ber`,它是 10^log10 的反对数)、相位 5e-15、眼高 / 眼宽 / log10 BER ≤ 2e-16;眼高 / 眼宽 / 相位 / log10 BER 没有一个在打印精度上变。
- ROADMAP P1 #2 的 x5 耦合敏感性用 0.12 重跑:名义裕度 −0.161,**仍然没有任何单个 ±20 % 的估计能翻转 FAIL**;最接近 0 的是介质厚 24 µm 的 −0.095、眼宽目标 0.70 UI 的 −0.101、bump 间距 138 µm 的 −0.107(0.11:−0.054 / −0.061 / −0.071);17 次运行 3 min 59 s(0.11 的 6 min 7 s)。

---

## [0.12.1] — 2026-11-03 — 段 10:GUI 健壮性(指纹逐位相同)

### 修复
- **每秒整页重绘**:回调主体搬到 `App.handle`,`render_keys()` 给页面 / 右栏 / 抽屉各一把渲染键,什么都没变的 tick 全部 `no_update`(HTTP 204);
  跑任务时每秒只重绘队列卡;标签页隐藏时轮询暂停(`wake` 5 s + 客户端回调)。
- **失败有反馈**:当前配置的运行失败 → 页面红色横幅(错误原文)+ This page 状态;旧结果只置灰保留。`current_result` 对"不是当前配置的结果"一律标 stale。
  worker 进程死掉(`BrokenProcessPool`)时进程池重建、任务标 failed 并说明。
- **磁盘缓存带版本号**:`{"version", "result"}`,别的版本或没有版本键的文件忽略(0.12.0 动了每一只眼,旧缓存会端旧数)。
- **编辑被拒说原因**:转换与 schema 校验都包进 `apply_edit`,`edit_error` 显示在抽屉底部与 This page 卡;int 字段拒绝非整数(`lanes.count` 4.5 以前静默成 4)。
- 场景栏按配置哈希找文件自己的运行(以前按 label,带 override 的运行冒充文件的结果);Queue 的 ✕ 只给排队中的任务(进程池无法中断已开始的);
  导出按钮改模式 id;`atexit` / `main` 的 `finally` 调 `shutdown()`。
- 可访问性:可点 Div 加 `role=button tabIndex=0`、Enter / 空格激活(`assets/keys.js`)、`:focus-visible` 轮廓;窄于 1100 px 单栏。
- `d2d_link.__version__` 与 pyproject 对齐(0.12.0 漏了),加测试。

### 测试
- `tests/test_gui.py` +8:tick 不重绘 / 点选 / 编辑 / 丢弃走 `App.handle`;失败路径;编辑拒绝;场景匹配;导出;缓存版本;`workers=1` 进程池(排队、取消、进度);`main()` 参数。
  套件 21 项 GUI 测试 19 s。无头 Chromium 实跑:0 条控制台错误,下载、抽屉、点选、键盘 Enter 开场景都通过。

---

## [0.12.0] — 2026-11-02 — 段 9b:可信度 C(数字会变:走线因果化、脉冲窗、Touchstone 带外、训练窗、报告标签)

### 修正(会动结论)
- **解析走线因果化**:`ChannelModel.from_rlgc` 在 L 上加皮肤效应的内电感 r_skin/(2π√f)(表面阻抗 (1 + j) r_skin√f 的虚部;vendored `skin_effect_rlgc`
  只给实部,H(f) 违反因果、丢掉有损线的群延时色散)。x1 25 mm:到达前能量 6.5 % → 1 % 主光标,IL −2.80 → −2.77 dB,σ_ISI 11.8 → 15.2 mV,
  **眼 215.6 mV / 0.774 UI → 209.7 mV / 0.761 UI**(眼宽裕度 +0.024 → +0.011)。`channel.skin_inductance: false` 复现旧模型。
  **示例 02 的 reach 35 mm → 25 mm**(30 mm 眼宽 0.747 UI 不过;对综述 25 mm 的比 1.40× → 1.00×)。
  **示例 05 的 x16 / 20 mm 模块(−30 dB 预设)从 PASS 变 FAIL**:最差 lane 5 眼宽 0.753 → 0.740 UI。x5 耦合模块更深地 FAIL(中间 lane 0.691 → 0.633 UI,裕度 −0.118 → −0.161);
  **示例 07 标准封装 24 GT/s 起不过**(之前 32 GT/s 起);**示例 08 带状线 x5 也不过**(0.761 → 0.748 UI)—— 到 0.11 为止「32 GT/s 标准封装的判定是布线假设」不再成立。
  上游 Halo_Serdes 同一问题,报告文本在会话 scratchpad `halo_upstream_skin_inductance.md`。
- **脉冲窗与光标数进配置**:`channel.n_freq` 默认 2048 → 8192(时间窗 128 → 512 UI),`sim.stat_cursor_reach`(每侧 256,旧写死 64)、
  `sim.stat_cursor_floor`(1e-6 × 峰值,旧 1e-9)。x1:+0.8 mV / +5e-4 UI;8192 → 16384 再变 < 2e-4 UI。
- **Touchstone 带外延拓** `channel/model.py::extend_band`:直通路径在文件带边以上按最后十倍频的 log|H| 斜率(不升)与群延时延拓,两种读法都走;
  耦合项带外仍填 0。有损 25 mm 线截到 50 GHz 的文件:眼宽对闭式 −0.013 → +0.002 UI。
- **训练窗**:`bathtub_around_the_eye(target, training_ber)` 对训练 BER 的开眼也扩窗(5 mm / 60 GHz / 100 fs:训练中心 −0.020 → −0.030 UI,真值 −0.030)。
- `rx.bw_hz ≤ sim.osr · f_N / 4`(跨字段校验):闭式噪声积到 ∞、脉冲与时域到网格 f_max,1 THz 极点差 1.8×。
- 报告层 `crosstalk` 段对 `xtalk: touchstone` 给文件自己的 Nyquist 耦合(`adjacent_source: file`),不再是预设 −30 dB 的 "model";
  lane 的 `extras["xtalk_adjacent_db"] / ["xtalk_source"]`。
- `StatResult.sigma_sampling_s` = √(高斯预算² + PI 步长²/12);`summary()` 与 GUI Inspector 打 "(+ PI step: … fs at the sampler)"(x5:296.5 → 328.2 fs)。

### 测试
- 新增 8 项:走线因果(提前一 UI 处能量 < 0.5 %)、窗 / 光标收敛、Touchstone 50 GHz 截断 + 砖墙对照、报告标签、`rx.bw_hz` 上限、训练窗、
  **低噪声 ISI 支撑一致性**(10 µV 噪声、1e-6,统计对时域 `samples` 1e6 符号 3 % 内)、`sigma_sampling_s`。
- `test_spur_dominated_link_both_engines_agree` 改为在调噪声的那个相位上跑时域(重跑统计会重新居中,误码数掉到 23 个)。

### 指纹与示例
- `fp_9a` → `fp_9b`:3100 项中 1557 变,全部在上面六条里;逐配置的新旧值见 LOG。10 个示例全部重跑并接受;README 的示例行同步。
- 示例 03 / 06:调好噪声后两引擎都钉在调噪声的那个相位上(`rx.sampling_phase_ui`),不再让统计引擎在加大的噪声下重新居中(关着的眼会把采样点挪到脉冲最高处,BER 低 3×、误码只剩 12 个);
  示例 07 的表列最差 lane 而不是中间 lane(24 GT/s 中间 lane 过、lane 1 不过);示例 08 的布线结论句按结果生成。

---

## [0.11.1] — 2026-11-02 — 段 9a:第二次体检后的卫生轮(指纹逐位相同,一处并列规则除外)

### 修复
- **CI 在 main 上红了四次**(0.10.0 起):`tests/test_spec_sources.py` 用了 3.11+ 的 `tomllib`(3.10 两个作业失败)—— 改为文本匹配;
  示例 08 带状线模块五条 lane 结果完全相同,`LinkResult.worst` 按浮点末位挑 lane,本机 1、CI 2 —— 裕度按 1e-9 取整后再比、并列取编号小的
  (示例 08 该行的最差 lane 变为 0,期望输出重新接受)。
- README 的一致性证据数字过期:示例 03 行 1.23 / 1.22 / 0.87 → 1.18 / 0.96 / 0.88,示例 06 行 → 0.80 / 0.72 / 0.75 / 0.84 / 0.83,40 mm 的 0.739 / 150 → 0.738 / 150.4;
  `cairn/engines.md` 里程碑 2 的表同步;"pytest 约 2 分钟" → 5–6 分钟。
- 派生数登记:`examples/derived.yaml`(README 的"串扰费 22 mV / 0.018 UI"),`example_drift derived` 从此把关。
- 铁律 6 进 CI:`fingerprint` 作业在 **push** 上也比对(基线 = 分支上一个 head,同一 runner),差异无 `numbers-move`(PR 标签或 head 提交信息里的词)即红;
  base 路径不再写死;两个工作流加 `permissions: contents: read`。
- 过期文字:USAGE "GUI 这一轮不做"、`form.py` "No GUI ships"、USAGE 示例列表补 08 / 09、ROADMAP P3 编号与 Touchstone 行、docs/gui.md 参数表补
  `--port/--host/--no-autorun`、`--also` 帮助文本与未知任务名的友好报错、`cairn/gui.md` 日期。

### 体检记录
- 第二次体检(2026-11-02)全文在会话 scratchpad `health_check_2026-11-02.md`,结论进 ROADMAP:P1 新增"解析走线非因果"(段 9b 修)。

---

## [0.11.0] — 2026-10-13 … 10-14 — 段 8 G1:浏览器 GUI 骨架(指纹逐位相同)

### 新增
- **`d2d_link.report`**:`budget_rows` / `report` / `to_markdown` / `sensitivity*` 从 `tools/budget_report.py` 搬进包(CLI 只剩入口);数字不变。
- **`d2d_link.gui`**(`pip install d2d-link[gui]`,`d2d-link-gui config.yaml`):Dash ≥ 3 浅色页面,"报告即界面" —— 标题句里的封装 / 速率 / 长度 / lane 数 /
  串扰 / 布线是控件,改一个入队重跑;段落 Verdict(三格 + 逐 lane 眼宽条 + "时序还是幅度判定"一句)、Clock-path jitter(fs 与方差占比)、
  Lanes & repair(按裕度排序的表)、Crosstalk、Receiver;左栏场景(`configs/*.yaml`,带上次判定与耗时)与目录;右栏本页来源、队列(进程池 2 个 worker,
  可取消,ETA)、导出(Markdown 与 CLI 逐字同文、JSON、overrides YAML)、未核实输入(survey 条目 + cite);抽屉 "All fields" 由 `form.SECTIONS` 生成,
  带来源标签(yaml / default / model / survey / override),只写 overrides。
- 测试(+8,`tests/test_gui.py`,不开浏览器):铁律 1 的 AST import 守卫、worker 结果可 JSON 且与示例 00 同数、各段含报表数字、导出同文、
  state 的 override / 来源分类、队列缓存命中、app 建页与编辑、每个 bundled 配置可打开。CI 新作业 `gui`(只有它装 Dash)。
- 文档:`docs/USAGE.md` GUI 段、`cairn/gui.md`;ROADMAP P1 #2 改为实跑事实(x5 耦合没有单个 ±20 % 估计能翻转 FAIL,裕度 −0.118);
  x16 / x5 耗时改为空闲机器的 29 / 21 s。

### G2(同一版本内追加)
- **lane 平面图**(Lanes & repair 段):每个物理 lane 一格,眼按比例画成六边形(宽 = UI,高 = 对 ±主光标的比例)叠目标 mask(虚线框),
  死 bump 斜纹、闲置半区 / 备用灰、最差 lane 琥珀、不过的红;点一格(或表里一行)选中,它的攻击 lane 虚线圈出,右栏 **Inspector** 显示该 lane 的
  眼对目标子弹条、浴盆、采样相位 / 抖动 / 噪声 / 光标数 / 串扰 / skew 残余 / 训练偏移。worker 结果里新增每 lane 的攻击 lane 物理编号(`engine.lanes.aggressors_of`)。
- **What flips the verdict 段**:敏感性是一个任务(`sensitivity` kind,1 + 2 × 旋钮次运行,`report.sensitivity(progress=)` 回报进度),按钮入队;
  完成后一句结论("没有单个 ±20 % 估计能翻转" / "N 个估计翻转")+ tornado(各旋钮低 / 高侧的最差 lane 裕度,名义线与判定边界)+ 表;
  导出的 Markdown 自动带上 `sensitivity_markdown`。
- **Eye & bathtub per lane 段**:所有 lane 的浴盆叠在一条轴上(log10 BER 截到 −60,目标虚线、采样相位菱形),选中 lane 在前。
- **Data rate × package 卡**(右栏):`rate_sweep` 任务 —— 当前配置在规范表的每个速率档各跑一次,格子 = 最小眼高 / 最小眼宽,红绿 = 过不过,
  一句"first failing rate"。
- 队列显示任务进度(n / total runs)与按进度估的剩余时间;`d2d-link-gui --also sensitivity,rate_sweep` 启动时就把它们排进队列。
- 测试 +3(敏感性与速率扫描任务内联、G2 各段与图、lane 选择与额外任务)。

### G3(同一版本内追加)
- **Sweeps 附录 A–C**:`sweep` 任务 kind(`params.axis`:`track_bw` / `local_pll_fn` / `reach`,每点一次 `run_link` + 闭式时钟残余),各一个按钮入队;
  完成后一句结论(残余减半的带宽 / 最宽眼的 f_n / 最后通过的长度)+ 眼宽与残余双轴曲线 + 表。x1 的 tracker 带宽扫描 12 点 18 s,
  眼宽 0.774(无跟踪器)→ 0.913 UI(10 GHz),与示例 01 同数。
- **Compare with**(左栏下拉):选另一个场景,它的运行自动入队,落地后在 Verdict 下方并排判定 / 损耗 / 时钟残余 / 最差 lane 眼与裕度,逐 lane 眼宽条左右对照。
- **磁盘缓存**:`JobManager(cache_dir)` 把每个结果按 (kind, 配置哈希, 参数) 存 JSON,默认 `~/.cache/d2d_link/gui`(`--cache DIR` / `--no-cache`),
  重启后同一配置秒开。`--compare PATH` 启动参数。
- 文档:`docs/gui.md`(启动参数、页面各段、耗时表、不做的);README 段 8;`cairn/gui.md` G3。测试 +2。

---

## [0.10.0] — 2026-10-13 — 性能轮(数字会变的那次;变化全部 ≤ 3.5e-7 UI / 2.4e-8 V)

### 变更
- **眼边求根贴细网格**:先在抖动核的细网格上二分到一格(这些相位的 ISI 模型浴盆已经建过,只花尾的钱),再做一步离网格的 Illinois,
  末了在几个 1e-3 UI 宽的括号里按 log 线性取边。x1 的边与 24 步求根同到 1e-7 UI;每 lane 省 ~1.8 s。无抖动(网格步 > base/4)时仍跑到 1e-5 UI 的完整 Illinois:一格里可能藏着几百个数量级的悬崖(段 3 的 1.026 UI 伪影)。
- **`half_eye` 用 Illinois 代替 60 步二分**:在 g(h) = √(−log₁₀ tail) 上做安全的 regula falsi(高斯尾在 log 域对 h 是二次的,g 近似线性),
  约 6 次求值到 0.1 µV;旧二分 60 次。
- **亚 bin 光标合成一个 3 抽头核**再与分布卷一次(核可交换;x1 的 130 个光标约 45 % 走这条路,`_shift_add` 调用 59.9k → 33.3k)。
- 用时:x1 每 lane 4.2 → 2.5 s;x5 耦合模块 80 → 40 s;x16 模块 64 s;示例 05 / 07 约 15 min → 231 / 313 s。
- **`data/` 进包**:规范表、模型预设与随库的时钟剖面搬到 `src/d2d_link/data/`,`pyproject` 声明为 package data;配置里仍写 `data/clock_profiles/x.yaml`,
  `resolve_data_file` 先找包内、再找仓库根、再找工作目录(`spec.SURVEY_FILE` / `PRESETS_FILE` 指向包内)。`pip install` 后不再依赖仓库路径(段 8 GUI 的前置)。
  文档里的 `grep` 命令路径同步;新测试 `test_data_ships_inside_the_package`。
- 指纹(`fp_p7` → `fp_perf`):872 / 3074 项变,全部由两处求根解释 —— eye_width ≤ 3.5e-7 UI、eye_height ≤ 2.4e-8 V、phase ≤ 1.6e-7 UI、
  log10 BER ≤ 1e-4(对 −296);光标 / 主光标 / σ_ISI 的 1e-9 级变化是在新相位上读出来的;时域的 4 个 BER、样本与眼迹随相位变。
  任何打印到 0.1 mV / 0.001 UI 的数字都不动;示例期望输出只变一行(示例 08 带状线的最差 lane 0 → 1:两 lane 裕度并列到 1e-7 UI)。

### 没做(记入 ROADMAP / `cairn/engines.md`)
- 尾按模型批量算(各模型网格不同,需按段 logsumexp;约 0.5 s/lane);攻击 lane 的 PRBS 播种**不改**:按物理编号是对的(见 engines.md)。

---

## [0.9.0] — 2026-10-13 — 段 7:收端机制(默认值保持旧行为;现有配置指纹逐位相同)

### 新增
- **收端前端带宽** `rx.bw_hz`:数据路径上的一阶极点(`channel/model.py::rx_response`),与发端极点、CTLE 一起进主脉冲与 FEXT / NEXT 脉冲;
  留空 = 平坦(段 1–6 的理想化)。时钟树带宽(`clocking.tree_bw_hz`)滤时钟相位,这是数据边沿的对应项 —— 关掉 ROADMAP 旧 P2 #2。
  x1 25 mm:前端 48 / 32 / 24 GHz 眼 215.6 → 208.8 / 196.5 / 179.9 mV(噪声在采样点)。
- **噪声在哪里进入** `rx.noise_at: sampler | input`:`input` 时 `noise_rms_v` 是前端输入处白噪声在奈奎斯特带内的 RMS(理想积分接收机的噪声带宽),
  采样器看到 σ · √(∫₀^∞ |H_fe H_ctle|² df / f_N)(`noise_shaping_gain`,tan 换元一次 quad,一阶极点闭式复现到 3e-10);要求有限 `bw_hz`。
  时域波形路径真的把网格白噪声滤过前端 × CTLE(块间保留滤波器状态)再按分数采样瞬间读出(`_NoiseFeed`),与积分值 1.5 % 内(网格带限 3 % 方差);
  `samples` 模式用边缘 σ。**CTLE 不再白拿增益**:35 mm / 32 GHz 前端,噪声在采样点时 6 dB 最好(222.7 mV),在输入时 4 dB 最好(179.0 mV,6 dB 168.8);
  行为级 CTLE 两极点一零点本身是低通,≤ 2 dB 峭度比不开还省噪声。`StatResult.extras` 新增 `noise_gain`、`sigma_noise_input_v`;
  `TimeResult.extras` 新增 `sigma_noise_v`、`noise_filtered`。
- **训练 BER** `rx.training_ber`:链路训练在眼监视器能看见的 BER 上找眼边并居中,浴盆不对称时中点偏离目标 BER 的中点,lane 按围绕实际采样点的
  对称开口付眼宽(`extras["training_centre_ui"]`、`extras["centre_offset_ui"]`);留空 = 目标 BER(旧行为)。x1 1e-3:偏 −0.00075 UI,眼宽 0.7741 → 0.7726;
  无抖动 8 mV 噪声的 25 mm 线偏 −0.034 UI(0.714 → 0.646);x5 耦合中间 lane 偏 −0.0235 UI、眼宽 0.691 → 0.644(有串扰的 lane 付 0.03–0.05 UI)。
- `budget_report.py`:报告新增 "Receiver" 段(前端、噪声口径与增益、CTLE、训练偏移);配置写了 `rx.bw_hz` 时 `--sensitivity` 把它列为 config 旋钮。
  表单字段同步;`docs/USAGE.md` 的 `rx` 行;新专题 `cairn/receiver.md`;示例 09 `09_receiver_front_end.py`。
- 测试(+7,`tests/test_receiver.py`):一阶极点闭式、默认不变与平坦前端、配置约束、CTLE 峭度的噪声单调性、前端极点让脉冲变慢与输入噪声缩眼、
  时域滤噪声落在积分上(采到的 RMS 3 % 内、BER 对 Q 函数 2× 内、samples 模式边缘 σ)、训练偏移按对称开口扣眼宽。

### 修复
- 段 7 自己的:第一版把训练中点当 `center`,"偏离中心"的判断永远为假、眼宽没扣;现在与目标中点比(配置固定的采样相位仍是它自己的中心)。

### 没做(记入 ROADMAP / `cairn/receiver.md`)
- bundled 配置仍是平坦前端 + 采样点噪声:前端带宽没有规范数字,是设计的主张,等用户给再改基线;随机 DCD 有意不加(与白抖动不可区分);
  训练的 deskew 分辩率与眼监视器样本数的统计误差。

---

## [0.8.0] — 2026-10-13 — 段 6:串扰物理(无实测数据版;现有配置指纹逐位相同)

### 新增
- **`channel.routing: microstrip | stripline`**:带状线均匀介质 ε_eff = ε_r,一阶 FEXT 为 0(估计给 −300 dB 下限),同几何的线更慢(L、C 由 ε_r 推出)。
  **32 GT/s 标准封装不过是微带假设的产物**:同几何布成带状线就过(示例 08)。
- **近端串扰** `channel.xtalk_next: none | coupled | fixed` + `next_db`,`lanes.reverse_adjacent` / `reverse_phase_ui`:模块边缘 lane 旁的
  反向 lane 在本 lane 的收端 die 上发射,后向波 K_b [p(t) − p(t − 2τ_c)],K_b = κ/4(coupled)或配置值(fixed),不经有损线;
  `next_response()`、`LinkConfig.next_ratio()` / `coupled_delay_s()`;引擎接口用 `"next"` 键(`xtalk_pulses["next"]`,攻击 lane 元组 `("next", 相位, 种子)`)。
  标准 25 mm:K_b −36.0 dB,两瓣 8.5 UI 相距;−14 dB 固定 NEXT 上两引擎 1e-4 处 2× 内。
- **单端多端口 Touchstone**(`channel.touchstone_mode: single_ended`、`touchstone_lanes`、`xtalk: touchstone`;`channel/touchstone_se.py`,
  vendored 读法不动):2N 端口(1..N 近端、N+1..2N 远端),每个 2 端口子网络用 vendored 的内插与端接;文件自己的耦合项成为串扰脉冲
  (`ChannelModel.xtalk_H`),距离 d 取两侧较强的那条。合成无损 3 lane 文件:|H| = 1,耦合 0.0707 对 0.0707,lane 间互易。
- `ForwardedClock.tree_wrap_fraction`(树延时在块内循环卷绕的比例:30 ps / 2^18 UI = 3.7e-6);`describe()` 增加 `routing`、`coupled_delay_ps`、
  `next_mode` / `next_db`;表单字段同步。示例 08 `08_crosstalk_physics.py`:x5 中间 lane 微带 143.1 mV / 0.691 UI(FAIL)对带状线 211.8 mV / 0.761 UI(PASS);
  边缘 lane 加 NEXT 眼宽 0.748 → 0.737;解析线合成的 6 端口文件与解析路径眼高差 0.12 mV。
- 测试(+6):带状线无一阶 FEXT 且线更慢、NEXT 脉冲(DC 抵消、1/(4τ_c) 处 2K_b、两瓣间距、只有 `reverse_adjacent` 的 lane 受害)、
  强 NEXT 两引擎 2×、单端 6 端口读回(|H|、耦合幅度、互易、配置约束)、树卷绕数、配置校验。

### 修复
- **Touchstone 信道的直流缺口**(M1 起就有,无示例使用、测试只查带内 |H|):vendored 内插把文件频带之外的传输项填 0,而本库的网格从 DC 开始,
  于是任何 Touchstone 信道的 H(0) = 0 —— 脉冲带一条长负尾,合成的 25 mm 文件把 182 mV 的眼读成 60 mV。`channel/model.py::fill_dc` 用带内最低
  两点按 √f 外推直流幅度(导体损耗的低频规律),上限 1、不低于最低点;两种读法都经过它。测试:文件路径与解析路径的光标和、主光标 2e-3 内一致。

### 没做(记入 ROADMAP / `cairn/crosstalk.md`)
- 真实封装耦合线 S 参数(用户确认拿不到);NEXT 反向 lane 的随机相位平均;文件里左右邻 lane 的区分;带状线二阶 FEXT;
  树带宽对数据边沿的等效滤波归段 7(收端前端带宽)。

---

## [0.7.0] — 2026-10-13 — 段 4:性能与深一致性(指纹逐位相同)

### 新增
- **深一致性点**:`tests/test_engines.py::test_one_in_a_million_point_within_2x`(1e-6,2.5e7 符号,套件内,~3 min);
  `tests/test_engines_deep.py`(`pytest -m slow`,默认排除):1e9 符号的 3e-8 点,每周由 `examples-full.yml` 的 `deep` 作业跑;
  `D2D_DEEP_SYMBOLS=2500000000 D2D_DEEP_BER=1e-8` 是真正的 1e-8 / 25 误码点(≈ 5 h,手动)。
- **流式抖动合成**:`ForwardedClock.synthesize_blocks()` 逐块产出;`run_time` 在 > 2^24 符号时流式消费(`_JitterFeed`),2.5e9 符号不再要 20 GB。
- **`sim.time_mode: samples`**:只算采样值(每符号光标按自己的采样瞬间线性内插,与波形路径 `np.interp` 同一算术;误码逐个相同,样本差 1e-12 V),
  `sim.time_cursor_floor`(默认 1e-6 × 主光标)是唯一近似。诚实结论:有损线的脉冲尾 130 UI 内都高于 1e-6,光标一个不少,
  **不比 FFT 波形快**(1e6 符号 9 s 对 6 s);短记忆信道(先进 2 mm、floor 1e-4)快 4×。无眼图轨迹。
- `run_link` 对邻接与残余 skew 相同的 lane 复用统计结果(x16 内侧 6 lane 一次算完);时域 `extras["mode" | "n_cursors_used"]`。

### 修改(逐位不变)
- 统计引擎:`_shift_add` 对 |c| < bin 的光标把两次相同加法合成 `a + a`(精确)、`log10_tail` 标量路径不 reshape、`_logsumexp` 一维快路径、
  `errstate` 只进一次、模型缓存上限 5 万。x1 每 lane 4.6 → 4.2 s。指纹 `fp_p3` → `fp_p4a` 2698 项逐位相同。
- `pytest` 默认 `-m 'not slow'`;`tools/run_examples.py` 默认超时 2400 s(段 3 已提)。

### 没做(会动数字,记入 ROADMAP P2 #0)
- 眼边求根相位贴细网格(省 ~1.8 s/lane,边差 ~1e-5 UI)、`half_eye` 60 → 30 步、方案里"快 10–50×"的只采样时域(理由见上)。
- 方案里的 `width_degrade` 非 2 幂、攻击 lane 按逻辑编号播种:前者 UCIe 的宽度只有 16 / 64 与其一半,非 2 幂是实验配置,不改;后者会动有串扰的时域数字,留给下一次。

---

## [0.6.0] — 2026-10-13 — 段 3:时钟模型保真(杂散、真反馈跟踪器、PLL 带宽口径、漫游频带、块缝、发端 DCD;附带眼边求根)

### 修改(模型)
- **杂散进两个引擎**(`clock/forwarded.py::spur_terms`):剖面 `spurs` 是确定性正弦相位项,发端杂散共模经 |E(1 − ρG)| 泄漏
  (ρ < 1 时另一项经 |E√(1−ρ²)G|,相位独立),本地 PLL 杂散经 |E·H_tree·(1 − H_pll)|。闭式 `JitterBudget.spur_s` = √(ΣA²/2)、
  `gaussian_s` 单列、`total_s` 功率相加;统计引擎把每条残余幅度作**反正弦核**与高斯核卷积(`jitter_quadrature(..., sinusoid_amplitudes_ui)`,
  远小于 σ 的并入方差);合成逐块加正弦、相位按全局边沿序号连续(无杂散的剖面不消耗随机数,实现逐位不变)。
- **跟踪器真反馈**:θ[k] = θ[k−1] + α(Δ[k−d] − θ[k−1−d]),L(z) = α z^{−d}/(1 − z^{−1} + α z^{−(d+1)});d = 0 与此前完全相同。
  `tracker_stability_margin(α, d)` ≤ 0 时 `ForwardedClock` 构造拒绝(此前 M2 的写法只延迟估计值,永不失稳)。
- **`local_pll_bw_hz` → `local_pll_fn_hz`**(它是 ω_n/2π,不是带宽);loader 读到旧键给 DeprecationWarning 并沿用;
  `local_pll_bw_3db_hz()` 报 −3 dB 带宽(2.48 f_n @ ζ = 1)。bundled 配置、示例、测试已改名。
- **漫游 RMS 的频带**:S0 由解析积分在 [`wander_floor_hz`, fs/2] 上归一(新字段,默认 fs/`jitter_block`,与闭式频带下沿一致),
  不再在块网格上求和;网格求和比积分多约 4%,bundled 的漫游项因此动 ~2%(x16 模块 clock_wander 81.4 → 83.7 fs 量级)。
- **发端占空比误差** `tx_dcd_ui`:对数据与前向时钟共模,直接用前向时钟边沿采样时抵消,有本地 PLL 重生成时钟时全部显现
  (`ClockingConfig.sampling_dcd_ui`);收端 `dcd_ui` 语义不变。
- **眼宽的边在真实浴盆上求根**(`StatisticalEngine.eye_edge`,regula falsi,容差 1e-5 UI):段 3 调试中发现两个网格点之间按 log BER 内插
  的边会被外侧那个点(低一百个数量级、由抖动核最外节点决定)带偏,眼宽随网格密度与核范围漂 —— 16 点网格 2e-3 UI,64 点 1e-3 UI。
  现在 16 与 128 点的眼宽相同到 1e-5。**体检里"短线眼宽 > 1 UI"(1.008–1.026)就是这个内插误差**:真实边给 0.993–0.995 UI;
  上限 1 UI 的截断保留,测试改为强制宽开口。
- 抖动核的相位网格不细于 base/256(fs 级杂散曾把网格逼细一千倍),范围多 2 个保护节点。

### 新增
- `ForwardedClock.block_step_ratio`(块边界一步 RMS / 块内一步 RMS,时域 `extras["block_step_ratio"]`):x16 模块 ≈ 2,分块合成有可测的缝,记入 ROADMAP。
- 报表:杂散行、`local_pll_fn_hz` / `local_pll_bw_3db_hz` / `spur_terms`;示例 04 打 f_n 与 −3 dB,"两个独立时钟"那行加上杂散项。
- 测试(+10,`tests/test_clock_fidelity.py`):杂散闭式 vs 合成 5%、本地 PLL 杂散经 1 − H、反正弦核归一与方差、杂散主导链路两引擎 1e-4 处 2× 内、
  延迟在反馈里(临界、失稳拒绝、峰化 > 1.03×、d = 0 不变)、−3 dB、旧键告警、漫游频带解析归一且与块长无关、块缝度量、Tx DCD 门控;
  统计:眼宽与相位网格无关(16 vs 128 点 2e-4 内)。

### 数字(与 0.5.0 比)
- x1:眼宽 0.775 → 0.774 UI(边求根),眼高 215.6 mV 不变;每 lane 2.8 → 4.6 s(求根相位不命中模型缓存,段 4 处理)。
- bundled 剖面的杂散很小:Wu19 本地 PLL 四条在 x16 模块采样器处残余 0.003–2.4 fs(`spur_s` 1.8 fs);示例 04 的 1 kHz 环路让 62 kHz 杂散全过,
  205.9 → 206.8 fs(杂散 19 fs)。x16 模块 2 MHz / 4 UI 跟踪器真反馈与旧写法差 0.04%。
- 示例 05:x16 八 lane 眼宽 −0.001 UI(边求根),最差 lane 5 228.4 mV / 0.753 UI,仍过;x64 最差 lane 54,眼宽 min 0.755。示例 07:标准 32 GT/s 中间 lane
  143.2 / 0.693 → 143.1 mV / 0.691 UI 仍不过;先进六档全过(4 GT/s 眼宽 0.979 → 0.960:粗网格上内插误差最大)。示例 03 三点、06 五点仍全在 0.5–2× 内
  (06 本地 PLL 点 1.03 → 0.80:杂散相位的随机数改变了噪声实现,40 → 31 误码)。`tools/run_examples.py` 默认单例超时 900 → 2400 s(05 / 07 现在各约 15 min,段 4 的性能目标)。

---

## [0.5.0] — 2026-10-13 — 段 2:结论可信度 B(一套几何驱动一切;数字再变一次,逐项解释在 `cairn/LOG.md`)

### 修改(模型)
- **L、C 由几何推出**(`config/schema.py::LinkConfig.rlgc`):`PACKAGE_RLGC` 只留 R_dc、R_skin、tanδ、G 与 **Z0**(50 Ω);
  L = Z0·√ε_eff / c、C = √ε_eff / (Z0·c),ε_eff 是叠层(w、h、ε_r)的 Hammerstad 值 —— 与 `channel/coupled.py` 的串扰估计共用一个
  介电常数。此前预设自带的 L、C 隐含 ε_eff 3.94 / 5.75,与叠层 ε_r 3.5 / 3.3 矛盾(体检 #3)。显式 `l_h_m` / `c_f_m` 仍可覆盖;
  新字段 `channel.z0_ohm`。标准封装 ε_eff 2.54、先进 2.38,Z0 恰为 50 Ω。
- **模型参数带来源**:`data/spec/model_presets.yaml`(18 条,全部 `source: model`,cite + note),`d2d_link.spec.preset()` 读取,
  `PACKAGE_RLGC / PACKAGE_STACKUP / PACKAGE_XTALK_DB` 由它生成;`grep -c "source: model"` = 18。两张表互不混放(loader 校验)。
- **发端带宽默认 2 × Nyquist**(`tx.bw_hz` 留空;`inf` = 理想边沿),`LinkConfig.tx_bw_hz` 解析。bundled 配置都显式 60 GHz,不受影响;
  库默认配置(测试、合成指纹例)因此变。
- **耦合长度**:`channel.coupled_length_mm`,Touchstone 信道配 `xtalk: coupled` 时必填(文件里没有走线长度);解析线默认 = `length_mm`。

### 新增
- `tools/budget_report.py --sensitivity`:对每条 `source: model` 预设与结论依赖的 `source: survey` 数(bump 间距)±20%、眼罩目标 ±10 mV /
  ±0.05 UI,列最差 lane 裕度并标出翻转 PASS/FAIL 的参数("哪些猜测决定结论")。`sensitivity()` / `sensitivity_knobs()` 可编程调用。
- 报表 JSON 增加 `channel_model`(RLGC 与 `rlgc_source: model`)、串扰 `adjacent_source`;`describe()` 增加 `stackup_source`、`coupled_length_mm`、
  `eps_eff`;示例 00 / 07 打印预设来源。
- 测试(+5):Z0 = √(L/C) = 50、c²LC = ε_eff(Hammerstad)、显式 L / Z0 / ε_r 覆盖;发端带宽默认与 `inf`;预设表 grep 计数与两表互斥;
  Touchstone + coupled 必填长度、耦合长度线性;敏感性报告在"目标贴着眼"的链路上标出 R_skin 与 Z0 翻转、R_dc 不翻转。

### 数字(与 0.4.0 比)
- 标准封装 25 mm @ 16 GHz 插损 −2.95 → **−2.80 dB**(介质损耗 ∝ √ε_eff:√2.54 / √3.94 = 0.80;导体损耗不变,Z0 本来就是 49.8 Ω);
  主光标 163.3 → 164.6 mV;x1 眼 209.8 mV / 0.772 UI → **215.6 mV / 0.775 UI**,相位 −0.0198 → −0.0078(线更快:延时 √ε_eff 比 0.80)。
- reach 扫描:每 5 mm 插损 −0.59 → −0.56 dB;**30 → 35 mm** 是最后通过的长度(35 mm 眼宽 0.747 → 0.753 UI);对综述 25 mm 的比 1.20× → 1.40×。
- 示例 05:x16 模块八个 lane 眼高 +4.6…+4.8 mV、眼宽 +0.002 UI,最差 lane 仍是逻辑 5(228.5 mV / 0.754 UI);x64 最差 lane 54 不变。
  示例 07:标准 25 mm 32 GT/s 中间 lane 138.7 mV / 0.685 UI → 143.2 mV / 0.693 UI,仍因眼宽不过;4–24 GT/s 过;先进 2 mm 六档全过。
  示例 03 / 06 八个 2× 点全部仍在 0.5–2× 内(1.18 / 0.96 / 0.88;1.03 / 0.74 / 0.75 / 0.84 / 0.83),工作点由二分重新找到。

---

## [0.4.0] — 2026-10-13 — 段 1:结论可信度 A(数字会变,逐项解释在 `cairn/LOG.md`)

### 修改(模型)
- **ISI 分布精确化**(`engine/statistical.py`):"枚举最大 12 个光标 + 高斯余项"换成电压网格上的精确移位相加分布
  (`sim.stat_isi_bin_v`,默认 50 µV;分数移位线性分到相邻两格)。一个光标也不丢。串扰眼由此收敛:x5 耦合模块中间 lane
  (349 个光标)bin 100/50/20/10 µV → 眼宽 0.6844/0.6848/0.68488/0.68490 UI;旧枚举给 0.671(M=12)且随 M 不收敛。
  `sim.stat_enumerate_cursors` 字段删除(配置文件里出现会被 loader 拒绝)。
- **log 域尾**:`log_ndtr` + logsumexp(numpy 实现;scipy 的每次调用 0.5 ms 开销占一半运行时间)。`StatResult.log10_ber` 是原始量,
  `ber` 是其反对数(1e-308 以下为 0.0);`bathtub_log10_ber` 同理。`summary()` 打 `BER 10^-436.0`。决策阈值处的尾按(模型、噪声)缓存。
- **最差 lane 按裕度**(`engine/lanes.py`):`LinkResult.worst` 取 `StatResult.margin = min(眼高裕度/目标, 眼宽裕度/目标)` 最小者;
  `log10_ber_worst` / `ber_worst`;`consistency_ratios` 用 log10 差。此前按 BER 取,1e-27 下全为 0.0,永远 lane 0。
- **偏心 lane 的眼宽**:采样点偏离眼中心(无跟踪器的 deskew 残余、固定相位)时眼宽取围绕实际采样点的对称开口
  `2·min(right − φ, φ − left)`,不再把整条浴盆的开口记给它。
- **相位参考**(`channel/model.py::LinkResponse.main_index`):脉冲半幅宽的中点,不再是峰值样本(平顶脉冲上峰值三次把窗口带偏)。
  bundled 配置的 `phase_ui` 整体平移,眼高 / 眼宽不因此改变。
- **眼宽硬上限 1 UI**:`extras["eye_width_clipped"]` / `eye_width_raw_ui`,`summary()` 与报表打 "(clipped)"。
  1 mm 无发端极点的线原始读数 1.026 UI → 1.000 (clipped)。
- **静态 skew 与跟踪器的口径**(`residual_skew_ui(cfg, skew, tracked=None)`):有每 lane 跟踪器时静态残余为 0(直流被环路跟掉),
  只剩 PI 量化;无跟踪器时保留 skew 模步长。此前两者同时计入。`standard_32g_x16_module` 八个 lane 的残余 skew 归零。
- **时域引擎的分块填充**(`engine/timedomain.py`):`n_tail` / `n_pre` 按实际相位 + skew + DCD + |抖动|max 加余量;
  采样点越界 **assert**,不再被 `np.interp` 静默钳位。

### 新增
- `StatResult.margin`、`log10_tail()`、`extras["sigma_isi_v" | "isi_bins" | "isi_bin_v" | "log10_ber_min"]`;
  `tools/budget_report.py` lane 表打 log10 BER 与 clipped;`tools/fingerprint.py` 记录 `log10_ber`。
- 测试(144 项):网格收敛(bin 100 vs 50 µV 眼宽差 < 0.002 UI)、log 域尾不下溢、眼宽 ≤ 1 UI 且有标志、最差 lane 按裕度(段 0 的 xfail 转正)、
  有跟踪器时残余 skew 为 0 且两 lane 相同。

### 数字(与 0.3.1 比;全文见 LOG)
- x1 25 mm:眼 209.8 mV / 0.772 UI 不变,相位 −0.0200 → −0.0198 UI;每 lane 2.8 s(旧 3–4 s)。
- reach 扫描:≤ 30 mm 眼高变 ≤ 0.2 mV;35–60 mm 眼高 +0.6…+3.4 mV、眼宽 +0.000…+0.007 UI(旧高斯余项在长线上悲观);30 mm 仍是最后通过的长度。
- x16 模块(fingerprint 网格):眼宽 +0.005 UI、眼高 −1…+3 mV、相位从 −0.02…−0.07 收到 −0.015 左右(skew 口径);x64:眼宽 0.8096 → 0.8155。
- 示例 03 / 06 的 2× 点逐行不变(统计 / 时域两边同一口径,工作点由二分重新找到同一处)。
- 示例 05:x16 模块最差 lane 从“永远 lane 0”(228.1 mV / 0.763 UI)变成逻辑 lane 5(223.7 mV / 0.752 UI,裕度最小);八个 lane 残余 skew 0;
  x64 最差 lane 54(物理 56)。示例 07:标准 25 mm 在 32 GT/s 的中间 lane 眼 137.5 mV / 0.671 UI → 138.7 mV / 0.685 UI,仍不过(眼宽);
  24 GT/s 0.789 → 0.791 UI;先进封装六档结论不变。

### 移除
- `IsiModel.isi_values / sigma_rest / n_enumerated`、`extras["n_enumerated" | "sigma_isi_rest_v" | "ber_min"]`、`sim.stat_enumerate_cursors`。

---

## [0.3.1] — 2026-10-13 — 段 0:卫生轮(体检后;指纹逐位相同)

### 修复
- 文档与数字:规范表是 **15** 条(此前 ROADMAP / CHANGELOG / LOG / spec-sources 都写 16);README 里"PLL 的 186 fs 一分不到采样器"改为
  "经前向时钟抵消,59.4 fs 经树的延时 / 带宽泄漏";"同一模块在 −30 dB 下能过"改为点明示例 05 与 07 是不同模块;`cairn/engines.md` 一行过期的
  测试点、`architecture-invariants.md` §3 "串扰不在本轮"、三篇专题的 `updated`;`tools/run_examples.py` docstring 的 Halo 残留;
  CHANGELOG 0.3.0 的 `test_coupled` 计数。
- 示例 02 第 47 行 `and/or` 写法永远打印字面量 `1e-27`:改为打印解析出的目标与来源(输出多了 `(source: survey)`,期望输出刷新)。
- `data/spec/ucie_survey.yaml` 文件头不再含标签字串:`grep -c "source: survey"` 恰好 = 15;测试断言的就是这条命令。
- ROADMAP:P1 #2 的复现步骤现在可跑(`configs/standard_32g_x5_coupled.yaml`,示例 07 改为加载它;先进封装的长度取规范表的 reach),
  编号连续,体检挂起的模型问题按分段方案登记在 P2 #0。

### 删除
- 死代码:`StatisticalEngine.eye_width / eye_edges`、`with_phase`、`core.prbs.prbs_bits`。

### 守卫(+4 测试,137 → 141;其中 1 项 xfail)
- 规范表:条目数 = 15、每条 survey 的 note 必含"未核实"、`grep -c` 计数;bundled 配置落在规范表包络内(摆幅等于表值、长度 ≤ reach、
  lane 数 ≤ 模块宽度、速率在速率档内)。
- 铁律 1:`config/`、`tools/`、`examples/` 里不得给字段赋规范数字(`data_rate_gtps=`、`swing_vpp=0.4`、`length_mm=25.0/2.0`、`1e-27`、眼罩);
  schema 里的两个默认值(32.0、0.4)显式放行,段 5 从表解析后移除放行。
- 最差 lane 按裕度取的测试先以 `xfail(strict)` 登记(段 1 修实现);"reach 与综述 2× 内"进测试套件。

### CI
- 测试矩阵 3.10 / 3.11 / 3.12 / 3.13;`test-floor` 作业钉 numpy 1.26 / scipy 1.11 / pyyaml 6.0 且不装可选依赖;
  `fingerprint` 作业:PR 上同一 runner 记录 base 与 head 并比对,有差异且无 `numbers-move` 标签即红,push 时只记录并存 artifact;
  pip 缓存、`concurrency` 取消;examples-full 的路径过滤加 `tools/**`。

## [0.3.0] — 2026-10-13 — 里程碑 3:串扰的耦合线估计、速率档扫描、时序预算报表

### 新增
- **耦合线串扰估计**(`channel.xtalk: coupled`,`channel/coupled.py`):从走线几何算远端串扰幅度 —— lane 间距默认取规范表里该封装的
  **bump 间距中值**(`source: survey`,100–130 → 115 µm;25–55 → 40 µm),线宽 / 介质厚度 / εr 取 `PACKAGE_STACKUP` 预设(模型估计,可逐项覆盖)。
  一阶耦合微带模型:耦合系数 κ = 1/(1 + (s/h)²),奇偶模速度差 (1 − ε_eff/ε_r)(Hammerstad ε_eff;均匀介质 → 本阶无 FEXT),
  X/H|_Nyq = 2π f_n · κ · (1 − ε_eff/ε_r) · len/(2v),封顶 −3 dB;第二邻 lane 取 2 倍间距。形状仍是 `fext` 模式的 k·(jf/fn)/(1 + jf/fn),只换幅度。
- **时序预算报表** `tools/budget_report.py config.yaml [-o x.md] [--json x.json]`:逐项抖动预算(fs 与 UI)、目标与来源、串扰参数、逐 lane 眼与裕度、
  lane 映射;示例 07 用它写出 32 GT/s 标准封装的报表。
- **示例 07**:规范表全部速率档(4–32 GT/s,source: survey)× 标准 25 mm / 先进 2 mm,x5 模块中间 lane,耦合串扰。
- 统计引擎:浴盆窗口**自适应** —— 目标 BER 处的开眼区碰到 ±0.5 UI 窗口边缘时向该侧再扩 0.5 UI(每侧最多一次)。平顶脉冲(短线、低速)
  的"峰值"落在平顶末端、整只眼在一侧,原来只读到半只眼(先进封装 4 GT/s 眼宽 0.516 → 0.982 UI)。未触边的配置逐位不变。
- 测试 +10(`test_coupled` 7、ρ < 1 多块平均 1、自适应窗口 1、示例数 1;127 → 137)。

### 数字
- 耦合线估计:标准封装 25 mm、115 µm 间距、h 30 µm → 最近邻 **−18.6 dB** @ 16 GHz(10 mm 时 −26.6);先进封装 2 mm、40 µm、h 4 µm → −56.9 dB。
  比 M2 的行为级预设(−30 / −24 dB)标准封装强 11 dB、先进封装弱 33 dB。
- 速率档(示例 07,x5 模块中间 lane):标准封装 25 mm 在 4–24 GT/s 全过,**32 GT/s 不过**(眼宽 0.671 < 0.75 UI,眼高 137.5 mV 仍远超 40 mV;
  −18.6 dB 的 FEXT 是主因,示例 05 用 −30 dB 预设时同一模块能过)。先进封装 2 mm:六档全过,眼宽 0.982(4 GT/s)→ 0.786(32 GT/s),眼高 317 → 298 mV;窗口修正前 4–16 GT/s 被截成 0.50–0.75 UI。
- 预算报表(标准 32 GT/s):总 327.0 fs,其中发端泄漏 120.5、本地 PLL 48.1、量化 140.7 fs。
- 指纹:对 M2 基线,旧值逐位相同;新键只有时域结果的 `bursts`。

## [0.2.0] — 2026-10-12 — 里程碑 2:多 lane 模块与收端本地时钟

### 新增
- **收端本地 PLL**(`clocking.local_pll_*`):从 pllsim 剖面(或白噪)来,II 型二阶环路**锁到前向时钟**(schema 拒绝没有环路带宽的
  本地 PLL,铁律 2);前向相位走 H、本地噪声走 1 − H。环路带宽 → ∞ 残余 → 0,→ 0 残余² = 发端 + 本地两路带内功率。
  这是原始简报里"本地时钟也从剖面来 / 带宽 → 0 时两路独立抖动之和"的物理实现;M1 的白路径噪声版是它的退化情形。
- **路径漫游**(`*_wander_s`、`wander_corner_hz`):一阶整形、按块网格归一到 RMS;MHz 级跟踪器因此有了意义(500 fs @ 1 MHz 角经 20 MHz
  跟踪剩 111 fs,同 RMS 白噪剩 95%)。
- **跟踪器延迟与相位插值器量化**(`track_delay_ui`、`pi_step_ui`):L(z) = α z^{−d}/(1 − (1−α)z^{−1});量化在时域真做 round,
  统计引擎把高斯核与 step 宽矩形卷积,`quantisation_sigma_s` = step/√12 与合成 5% 内吻合。
- **lane 间 FEXT 串扰**(`channel.xtalk: fext`):X/H = k·(jf/f_n)/(1 + jf/f_n),幅度按封装预设(`PACKAGE_XTALK_DB` −30 / −24 dB @ Nyquist,
  **模型估计**)或显式给;邻 lane 按**物理**邻接(±1、±2),死 lane 与闲置备用 lane 静默,修复重映射改变邻接;攻击 lane 的相对 skew
  决定串扰脉冲的读取位置。统计引擎把串扰光标与 ISI 同等枚举 / 并方差;时域引擎给每个攻击 lane 独立 PRBS 与分数延迟脉冲。
- `TimeResult.error_bursts`:误码簇数(间隔 > 64 符号算新簇);慢漫游下误码成簇,Poisson 置信区间失效,簇数才是样本量。
- `configs/standard_32g_x16_module.yaml`;示例 04(本地 PLL 带宽)、05(x16 / x64 模块:skew、串扰、修复)、06(新机制上的一致性);
  `data/clock_profiles/bench_wu19_spll_frac_52m_6p253g.yaml`(本地 PLL 用)。

### 数字
- 本地 PLL(示例 04,发端 Markulic SSPLL 186.2 fs,本地 Wu19 SPLL 88.0 fs):环路 1 kHz 残余 205.9 = √(186.2² + 88.0²);10 THz 0.000 fs。
  前向时钟体系下发端泄漏与本地噪声都随环路带宽**同向**下降(132.7 → 98.3、52.7 → 26.5 fs,10 kHz → 1 GHz);折中来自环路前的时钟路径噪声:
  300 fs 白噪的最优在 2.5e7 Hz(100.9 fs,对 1e4 Hz 的 205.8 与 1e10 Hz 的 323.3)。模块配置里本地环路 1 MHz 的总残余 295.2 fs,
  10 MHz 298.1(漫游 142 → 169 fs 过来了)。跟踪器延迟 0 / 4 / 32 UI 几乎无差(294.9 / 295.2 / 296.2 fs);PI 步长 1/64 UI 加 32 fs
  (眼宽 0.780 → 0.768),1/16 UI 加到 636 fs(0.724)。
- 模块(示例 05,标准封装 x16、20 mm、lane 5 死、降宽到上半 x8):8 lane 全过,眼高 212.1–228.1 mV、眼宽 0.752–0.768 UI,
  最差 lane 眼宽 0.752 对目标 0.75(survey)只剩 0.002 UI;串扰关掉最小眼高 233.4 mV / 眼宽 0.770;预设 −30 dB 的串扰费 21 mV / 0.018 UI;
  −20 dB 时 155.2 mV / 0.688 UI,链路 FAIL。先进封装 x64、两死 lane、4 备用:64/64 通过,52 个逻辑 lane 重映射,邻 lane 数分布
  [0, 0, 2, 10, 52](0..4 个),眼高 237.2–283.2 mV,眼宽最小 0.755 UI。
- 一致性(示例 06,2e6–4e6 符号):本地 PLL 有色时钟噪声 0.92(36 误码)、量化 + 4 UI 延迟跟踪器 0.74(29)、x3 模块 −14 dB 串扰中间 lane
  0.86(56;边 lane 0.90 / 0.92)、先进封装 + CTLE + 0.06 UI DCD 0.80(31)、路径漫游 2.5 ps/路径经 2 MHz 跟踪器 + 噪声 0.82(32);五点 0.74–0.92,误码都各在自己的簇里(36 误码 35 簇等)。
  第一次 5 ps 纯漫游点 0.30×(113 误码只有几簇),见 LOG。
- M1 指纹:2016 值里 1594 个旧值**逐位相同**,422 个"None →"全是新键(每 lane 新增 3 个 extras,新配置 1 个)。

### 测试
- 103 → 127 项(`test_local_pll` 10、`test_xtalk` 7、`test_engines_m2` 4、law 2 静态测试改写,`test_examples` 参数化到 7 个示例)。

## [0.1.0] — 2026-10-12 — 里程碑 1:标准封装、32 GT/s、1 lane、前向时钟 DDR 的时序预算

### 新增
- **配置层**(`config/`):frozen `LinkConfig`(封装、速率、lane、时钟方案、发端、收端、仿真、目标),严格键的 YAML 加载与
  dotted 覆盖,`form.py::SECTIONS` 按 Halo 的方式声明全部表单字段(GUI 不做,字段声明留着,测试保证与 schema 双向一致)。
- **规范数字表**(`data/spec/ucie_survey.yaml` + `spec/`):15 条,全部 `source: survey`,每条带出处与"未核实";引擎按 key 取,
  结果打印 `source: xxx`。`grep "source: survey"` 一次列全。
- **前向时钟模型**(`clock/forwarded.py`,铁律 2):数据与前向时钟共享发端 PLL 的定时抖动(pllsim 剖面或白噪),`correlation`、
  数据 / 时钟 / 树三路独立白抖动、树延时与带宽、逐 lane 一阶零延迟相位跟踪器;闭式预算与逐符号合成同一张 FFT 网格。
  相关 = 1 残余恰为 0;跟踪带宽 ∞ → 0;无跟踪 → 独立功率和;全开情形闭式 / 合成 < 5%。
- **信道**(`channel/`):解析有损传输线(长度、介损、趋肤;标准 / 先进封装 RLGC 预设,可逐项覆盖),Touchstone 经 vendored Halo 读法;
  发端一阶带宽,可选 1 级 CTLE 行为模型;统一到 `sim.osr` 的脉冲响应。
- **统计引擎**(`engine/statistical.py`,主引擎):枚举最大 12 个 ISI 光标 + 高斯余项,解析 `erfc` 尾,到 1e-27 不受 FFT 精度限制;
  抖动在相位轴上以 ≤ σ/4 步长、±12σ 梯形积分;DDR 占空比误差;眼高 / 眼宽在目标 BER 处;采样相位取眼开区间中点。
- **时域引擎**(`engine/timedomain.py`,校核):分块(含过去 / 未来符号)fftconvolve,逐符号前向时钟残余采样,采样点高斯噪声,
  PRBS15/31 向量化;眼图折叠与采样值分布。
- **多 lane 层**(`engine/lanes.py`,铁律 4):逐 lane skew(显式或随机)、deskew 步长的残余、`none` / `spare` / `width_degrade`
  三种修复、公共前向时钟、最差 lane 判定;`lanes.count = 1` 与 x4 的 lane 0 逐位相同。
- **示例 00–03** 与 `examples/expected/`;**工具** `fingerprint.py`(铁律 6)、`example_drift.py`、`run_examples.py`、`vendor_check.py`
  (polar_tx 规矩,`--strict`,完整 SHA);**CI** lint + 测试(3.10 / 3.12)+ 示例冒烟 + vendor 漂移 + examples-full。
- **vendored**:Halo_Serdes@c13da1e6 `channel/touchstone.py`、`channel/analytic.py`、`channel/response.py`(adapted:一行 import)、
  `core/waveform.py`;pll_simulator@00e48a2f `core/colored.py`、`core/jitter.py`。

### 数字(标准封装 25 mm,`configs/standard_32g_x1.yaml`)
- 信道 −2.95 dB @ 16 GHz,主光标 163.3 mV / 200 mV。PLL 带内 186.2 fs,采样器残余 295.3 fs(树泄漏 59.4、数据路径 199.9、
  时钟路径 183.6、树 100.0,功率和)= 0.0095 UI。
- 眼高 209.8 mV / 眼宽 0.772 UI @ 1e-27,对综述目标 40 mV / 0.75 UI 裕度 +169.8 mV / +0.022 UI。
- reach 扫描:30 mm 最后通过,35 mm 眼宽 0.747 UI 不过(眼高 163 mV 仍远超 40 mV);综述 25 mm,比 1.20×。
- 跟踪带宽:白路径抖动下 100 MHz 以下几乎不动(295.4 → 291.0 fs),1 GHz 253.6,半程 4.16 GHz,∞ → 0。
- 统计 / 时域(示例 03):噪声主导 1e-6 处 1.23(24 误码 / 2e7 符号)、抖动主导 1e-6 处 1.22(16 / 2e7)、混合 1e-5 处 0.87(17 / 2e6);
  测试三点(可测 BER 1e-4 量级)0.91 / 0.85 / 混合。

### 测试
- 103 项(`pytest -q`),每条铁律至少一个文件:`test_config` / `test_invariants`(1)、`test_forwarded_clock`(2)、
  `test_engines`(3)、`test_lanes`(4)、`test_spec_sources`(5)、`test_fingerprint`(6),加剖面、信道、统计、时域、vendor、
  drift 工具、示例可导入。
