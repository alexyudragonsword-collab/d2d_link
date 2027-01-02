# 参与贡献

这个库的产品是**结论**:这条 D2D 链路在这个封装、速率、lane 数、时钟方案下够不够规范的原始 BER(0.17.0 起按 速率 × 封装 查表:32 GT/s 1e-15,低速 1e-27)。所以对改动的要求是可证明:
要么证明没让任何数悄悄变(`tools/fingerprint.py`),要么说清楚哪些数变了、为什么(CHANGELOG + `examples/expected/`)。

## 先读

1. `AGENTS.md`:六条铁律。2. `cairn/architecture-invariants.md`:每条靠什么执行。3. `cairn/engineering-pitfalls.md`。4. `ROADMAP.md`。

## 推送前

```bash
ruff check src/ tests/ examples/ tools/
pytest -q                                   # 约 5–6 分钟
python tools/run_examples.py --smoke
```

| 改了什么 | 再做什么 |
|---|---|
| 引擎 / 时钟 / 信道 / 配置 —— 任何本不该改数的改动 | 基线上 `python tools/fingerprint.py record before.json`,改完 `record after.json`,`compare`;重构必须逐位相同 |
| 可能改示例输出的改动 | 全尺寸 `python tools/run_examples.py --jobs 2 --save new/`,`python tools/example_drift.py compare new/`,改文档后 `accept new/` |
| `src/d2d_link/vendor/` | 不要原地改;从上游重新拷贝并更新 header 的完整 SHA,跑 `tools/vendor_check.py --strict --fail-on-skip --siblings ...` |
| 新配置字段 | schema 加字段 + `__post_init__` 校验 + `config/form.py::SECTIONS` 加一行(测试要求双向一致) |
| 规范数字 | 在共享库 spec_sources 改(`data/ucie.yaml`),再在本库重新 vendor + pin(`src/d2d_link/vendor/spec_sources/`,`tools/vendor_check.py --strict` 核对);没有原文就 `source: survey` + 出处 + "未核实";本库不就地改 vendored 文件;UCIe 规范本身的许可禁止交给 AI,不要贴进来 |

## 约定

- 改动在 `feat/*` 分支上开 PR 合 main。动了指纹的每个提交,**标题**里带 `(numbers-move`(后接 `)`、`:` 或 `,`;只认提交说明的第一行,正文里的不算,合并默认标题里的分支名也不算);不动数的提交不带。合并提交通常不用带:CI 会把合并进来的提交逐个与各自的父提交比,合并提交本身与「两边指纹的三方合并」比(`tools/fingerprint_walk.py`);只有合并自己改了数(手工解冲突改了值、丢掉一边动的数、把两边对同一个值的不同改动合在一起)时,合并提交的标题才要带标记。没有别的放行方式:PR 标签 `numbers-move` 0.19.3 起不再读(它只放行 PR 那次运行,合进 main 后照样红)。功能分支上合并 main、force-push 都可以:已经在 main 上的提交不归分支负责,force-push 后整条分支从与 main 的分叉点重新判。 合并进 main 用 merge commit,不要 squash:squash 的提交标题是 PR 标题,PR 里各提交标题上的标记就丢了,PR 是绿的、main 红,事后无从补(0.20.3)。
- 代码注释、docstring、图表文字用英文;`README.md`、`docs/`、`CHANGELOG.md`、`ROADMAP.md`、`cairn/` 用中文。
- 注释写为什么,不写是什么。
- 新算法配闭式单测(解析 BER、退化情形、恒等式),涉及两个引擎的在 LTI + 高斯下要在 2× 内。
