"""Example 11: what jitter can the x16 module afford, and where can it come from?

Example 10 found that on the x16 module the clock tree's length does nothing.
The receiver's local PLL (1 MHz natural frequency) re-times the forwarded
clock, so the Tx PLL's floor above it is not tracked whatever the tree. Even a
-155 dBc/Hz floor leaves the worst lane at 0.753 UI with the configs' 32 GHz front end
(before 0.20.0 a flat front end gave 0.779; 0.714 at 1e-27, before 0.17.0). This example asks the
module's own question: how much residual jitter can it afford, and which
design levers buy the difference?

1. **The affordable sigma.** Everything else held (crosstalk, skew residual,
   the 1/64 UI PI step, noise), the worst lane's eye width falls with the
   Gaussian RMS of the sampling residual alone. The curve is read by scaling
   every jitter source together (the config's white and wander terms by g,
   both PLL profiles by 20 log10 g dB), and sigma* is where it crosses the
   eye-width target (0.65 UI at 32 GT/s since 0.14.0; 0.75 UI before) at the
   table's raw BER (1e-15 at 32 GT/s since 0.17.0; 1e-27 before). (Until 0.13.5 only the data path's white term moved; with
   the 0.13.6 far-end shape the module's eye no longer reaches the target
   even with that term at zero.)
2. **Levers one at a time**, in closed form (``ForwardedClock.budget``):
   - the Tx PLL floor (variants as in example 10);
   - the per-lane tracker's bandwidth;
   - the local PLL's natural frequency;
   - the paths' wander;
   - the data path's white jitter;
   - the tree's own jitter.

   For each: the total sigma, and the eye the curve in (1) predicts.
3. **Combinations**: floor x tracker x data path x wander, predicted
   pass / fail.
4. **Confirmation**: full module runs on combinations either side of the
   line, predicted against computed eye width. The statistical engine sees
   the residual as one Gaussian sigma (plus the PI step's box and the
   spurs), so the reading in (1) is exact by construction, not an
   approximation. What (4) checks is the bookkeeping: the closed form and
   the engine agree, and the worst lane does not change. The jitter's
   spectrum matters only to the time engine.

No model change; every point is a dataclass replace of
``configs/standard_32g_x16_module.yaml``, floor variants through
``clocking.pll_profile``.
"""

import dataclasses
import itertools

import numpy as np

from _common import CONFIGS, OUT, pll_floor_variant, plt_or_none
from d2d_link.clock.forwarded import ForwardedClock
from d2d_link.config import load_config
from d2d_link.engine import run_link

x16 = load_config(CONFIGS / "standard_32g_x16_module.yaml")
ck0 = x16.clocking


def clocked(**kw):
    if "floor" in kw:
        kw["pll_profile"] = pll_floor_variant(ck0.pll_profile, kw.pop("floor"))
    return dataclasses.replace(x16, clocking=dataclasses.replace(ck0, **kw))


def sigma_fs(cfg) -> float:
    return 1e15 * ForwardedClock(cfg).budget().total_s


base = run_link(x16)
ew_target = base.worst.targets["eye_width_ui"][0]
b0 = ForwardedClock(x16).budget()
TERMS = {"Tx leak": "common_leak_s", "local PLL": "local_pll_s", "data path": "data_path_s",
         "data wander": "data_wander_s", "clock path": "clock_path_s", "clock wander": "clock_wander_s",
         "tree": "tree_s", "spurs": "spur_s"}
print(f"x16 {x16.package.kind} package, {x16.channel.length_mm:g} mm, {x16.data_rate_gtps:g} GT/s, crosstalk {x16.channel.xtalk}, "
      f"PI step {x16.pi_step_ui:g} UI; local PLL {ck0.local_pll_fn_hz / 1e6:g} MHz, tracker {ck0.track_bw_hz / 1e6:g} MHz "
      f"({ck0.track_delay_ui} UI latency)")
print(f"bundled residual {1e15 * b0.total_s:.1f} fs = "
      + " + ".join(f"{k} {1e15 * getattr(b0, a):.1f}" for k, a in TERMS.items() if getattr(b0, a) > 0.0) + " fs (in power)")
print(f"worst lane {base.worst.lane}: {base.eye_width_min_ui:.4f} UI against {ew_target:g} UI -> link {'PASS' if base.passes else 'FAIL'}\n")

# ------------------------------------------------- 1. the affordable sigma
JITTERS = ("data_path_rj_s", "clock_path_rj_s", "tree_rj_s", "data_path_wander_s", "clock_path_wander_s")


def scaled(g: float):
    """Every jitter source of the module scaled by ``g``: the config's white
    and wander terms by g, both PLL profiles by 20 log10 g dB."""
    kw = {k: g * getattr(ck0, k) for k in JITTERS}
    db = 20.0 * np.log10(max(g, 1e-6))
    return clocked(pll_shift_db=ck0.pll_shift_db + db, local_pll_shift_db=ck0.local_pll_shift_db + db, **kw)


print("1. worst-lane eye width against the residual's Gaussian RMS (every jitter source scaled by g)")
print(f"{'g':>6s} {'sigma [fs]':>11s} {'eye width min [UI]':>19s} {'worst lane':>11s}")
curve = []                                                  # (sigma fs, eye width UI)
by_g = {}
for g in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0):  # 1.5 since 0.14.6: section 4's points past sigma* need the curve; 2.0 since 0.17.0 (1e-15 at 32 GT/s)
    c = scaled(g)
    r = base if g == 1.0 else run_link(c)
    curve.append((sigma_fs(c), r.eye_width_min_ui))
    by_g[g] = r.eye_width_min_ui
    print(f"{g:6g} {curve[-1][0]:11.1f} {r.eye_width_min_ui:19.4f} {r.worst.lane:11d}")
# sigma*: regula falsi on g between the bracketing grid points
gs = sorted(by_g)
if by_g[gs[0]] < ew_target:
    raise SystemExit(f"even a quarter of every jitter source leaves the module below {ew_target:g} UI")
i = next((k for k in range(len(gs)) if by_g[gs[k]] < ew_target), None)
if i is None:
    raise SystemExit("the module passes with every jitter source scaled up: nothing to find")
lo, hi = gs[i - 1], gs[i]
w_lo, w_hi = by_g[lo], by_g[hi]
for _ in range(8):
    m = lo + (w_lo - ew_target) * (hi - lo) / (w_lo - w_hi)
    wm = run_link(scaled(m)).eye_width_min_ui
    if abs(wm - ew_target) < 2e-4:
        break
    if wm >= ew_target:
        lo, w_lo = m, wm
    else:
        hi, w_hi = m, wm
sigma_star = sigma_fs(scaled(m))
curve.append((sigma_star, wm))
curve.sort()
sig, ew = np.array(curve).T
today = 1e15 * b0.total_s
gap = np.sqrt(abs(today ** 2 - sigma_star ** 2))
print(f"  sigma* = {sigma_star:.1f} fs (eye {wm:.4f} UI at g = {m:.3f}): the module affords {sigma_star:.0f} fs "
      f"against {today:.1f} fs today -- " + (f"{gap:.0f} fs (in power) has to go\n" if today > sigma_star
                                              else f"{gap:.0f} fs (in power) of headroom\n"))


def predicted(s: float) -> float:
    """The worst lane's eye at residual sigma ``s`` read off the curve (nan
    outside the curve's range, g = 0.25 .. 1.5)."""
    return float(np.interp(s, sig, ew)) if sig[0] <= s <= sig[-1] else float("nan")


def fmt_pred(s: float) -> str:
    v = predicted(s)
    if np.isnan(v):
        return f"> {ew[0]:.4f}" if s < sig[0] else f"< {ew[-1]:.4f}"
    return f"{v:.4f}"


# ------------------------------------------------------ 2. levers one by one
LEVERS = [
    ("bundled", {}),
    ("Tx PLL floor -150 dBc/Hz", {"floor": -150.0}),
    ("Tx PLL floor -155 dBc/Hz", {"floor": -155.0}),
    ("tracker 5 MHz", {"track_bw_hz": 5e6}),
    ("tracker 10 MHz", {"track_bw_hz": 10e6}),
    ("local PLL 0.1 MHz", {"local_pll_fn_hz": 1e5}),
    ("local PLL 10 MHz", {"local_pll_fn_hz": 1e7}),
    ("wander 100 fs per path", {"data_path_wander_s": 100e-15, "clock_path_wander_s": 100e-15}),
    ("no wander", {"data_path_wander_s": 0.0, "clock_path_wander_s": 0.0}),
    ("data path 100 fs", {"data_path_rj_s": 100e-15}),
    ("tree jitter 50 fs", {"tree_rj_s": 50e-15}),
]
print(f"2. levers one at a time (closed form; eye predicted from the curve in 1, sigma* {sigma_star:.1f} fs)")
print(f"{'lever':>26s} {'sigma [fs]':>11s} {'change [fs]':>12s} {'eye width [UI]':>15s} {'pass':>5s}")
lever_sigma = {}
for name, kw in LEVERS:
    s = sigma_fs(clocked(**dict(kw)))
    lever_sigma[name] = s
    print(f"{name:>26s} {s:11.1f} {s - lever_sigma['bundled']:+12.1f} {fmt_pred(s):>15s} {'yes' if s <= sigma_star else 'no':>5s}")
best_single = min(lever_sigma.items(), key=lambda kv: kv[1])
if lever_sigma["bundled"] <= sigma_star:
    print(f"  the bundled design is already within sigma*; the largest single lever, '{best_single[0]}', "
          f"widens the headroom to {np.sqrt(sigma_star ** 2 - best_single[1] ** 2):.0f} fs (in power)\n")
elif best_single[1] > sigma_star:
    print(f"  no single lever reaches sigma*; the largest, '{best_single[0]}', leaves {best_single[1]:.1f} fs\n")
else:
    print(f"  '{best_single[0]}' alone reaches sigma*\n")

# --------------------------------------------------------- 3. combinations
FLOORS = (-145.0, -150.0, -155.0)
TRACKERS = (2e6, 10e6)
DATA_RJ = (200e-15, 100e-15)
WANDER = (200e-15, 100e-15)
print("3. combinations, total sigma [fs] (* = within sigma*, predicted to pass)")
cols = list(itertools.product(DATA_RJ, WANDER))
print(f"{'floor':>6s} {'tracker':>8s} " + " ".join(f"{'dp ' + format(1e15 * d, 'g') + ' / w ' + format(1e15 * w, 'g'):>17s}"
                                            for d, w in cols))
combos = {}
for fl, tb in itertools.product(FLOORS, TRACKERS):
    cells = []
    for d, w in cols:
        kw = {"floor": fl, "track_bw_hz": tb, "data_path_rj_s": d, "data_path_wander_s": w, "clock_path_wander_s": w}
        s = sigma_fs(clocked(**dict(kw)))
        combos[fl, tb, d, w] = (s, kw)
        cells.append(f"{s:6.1f}{'*' if s <= sigma_star else ' '}")
    print(f"{fl:6g} {tb / 1e6:6g} M " + " ".join(f"{c:>17s}" for c in cells))
passing = sorted((v[0], k) for k, v in combos.items() if v[0] <= sigma_star)
print(f"  {len(passing)} of {len(combos)} combinations pass; at the bundled 200 fs data path and 200 fs wander none does"
      if not any(k[2] == 200e-15 and k[3] == 200e-15 for _, k in passing) else f"  {len(passing)} of {len(combos)} pass")
cheapest = [k for _, k in passing if k[0] == -145.0]
if cheapest:
    print("  at the bundled -145 dBc/Hz floor: " + "; ".join(
        f"tracker {k[1] / 1e6:g} MHz, data path {1e15 * k[2]:g} fs, wander {1e15 * k[3]:g} fs" for k in cheapest))
print()

# -------------------------------------------------------- 4. confirmation
def raised(field: str, s_target: float):
    """The bundled module with one jitter term raised until the closed-form
    total reaches ``s_target`` fs (bisection): a point beyond sigma* whose
    sigma comes from a single source, not from scaling them all."""
    lo, hi = getattr(ck0, field), 5e-12
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if sigma_fs(clocked(**{field: mid})) < s_target else (lo, mid)
    return clocked(**{field: hi})


# either side of the line: the cheapest and the dearest passing combination of 3,
# and -- when every combination passes (0.65 UI, 0.14.0 on) -- two designs past
# sigma*, each with its extra jitter from one source only
picks = []
if passing:
    for s, k in (passing[-1], passing[0]):
        picks.append((f"-{-k[0]:g} / {k[1] / 1e6:g} M / dp {1e15 * k[2]:g} / w {1e15 * k[3]:g}", clocked(**dict(combos[k][1]))))
fails = sorted((v[0], k) for k, v in combos.items() if v[0] > sigma_star)
for s, k in fails[:1] + fails[len(fails) // 2:len(fails) // 2 + 1] if fails else []:
    picks.append((f"-{-k[0]:g} / {k[1] / 1e6:g} M / dp {1e15 * k[2]:g} / w {1e15 * k[3]:g}", clocked(**dict(combos[k][1]))))
if not fails:
    picks.append((f"data path raised to {1.08:g} sigma*", raised("data_path_rj_s", 1.08 * sigma_star)))
    picks.append((f"wander raised to {1.15:g} sigma*", raised("data_path_wander_s", 1.15 * sigma_star)))
print("4. confirmation: full module runs either side of the line")
print(f"{'design':>36s} {'sigma [fs]':>11s} {'predicted [UI]':>15s} {'computed [UI]':>14s} {'worst lane':>11s} {'link':>5s}")
confirm = []
for label, c in picks:
    s = sigma_fs(c)
    r = run_link(c)
    confirm.append((s, r.eye_width_min_ui))
    print(f"{label:>36s} {s:11.1f} {fmt_pred(s):>15s} {r.eye_width_min_ui:14.4f} {r.worst.lane:11d} {'PASS' if r.passes else 'FAIL':>5s}")
inside = [(s, w) for s, w in confirm if not np.isnan(predicted(s)) and s <= sig[-1]]
if inside:
    err = max(abs(predicted(s) - w) for s, w in inside)
    print(f"  largest prediction error on the curve's range {err:.4f} UI ({len(inside)} points): the statistical engine takes the "
          "residual as one Gaussian sigma, so whichever term the sigma comes from the curve holds; what is left is its "
          "linear interpolation")
    print("  (a point outside the curve's range is only bounded by its end)\n")

# ------------------------------------------------------------------ figure
plt = plt_or_none()
if plt is not None:
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw={"width_ratios": [1, 1.2]})
    a.plot(sig, ew, "o-", color="C0", label="every jitter source scaled by g")
    if confirm:
        cs, cw = np.array(confirm).T
        a.plot(cs, cw, "s", color="C3", label="combinations (section 4)")
    a.axhline(ew_target, color="k", lw=0.8)
    a.axvline(sigma_star, color="0.5", lw=0.8, ls=":")
    a.set_xlabel("residual jitter, Gaussian RMS [fs]")
    a.set_ylabel("worst-lane eye width [UI]")
    a.set_title(f"x16 module: sigma* = {sigma_star:.0f} fs")
    a.legend(fontsize=7)
    names = [n for n, _ in LEVERS]
    vals = [lever_sigma[n] for n in names]
    b.barh(range(len(names)), vals, color=["C2" if v <= sigma_star else "C7" for v in vals])
    b.axvline(sigma_star, color="0.5", lw=0.8, ls=":")
    b.set_yticks(range(len(names)), names, fontsize=7)
    b.invert_yaxis()
    b.set_xlim(min(vals) * 0.8, max(vals) * 1.02)
    b.set_xlabel("residual jitter [fs] (closed form)")
    b.set_title("one lever at a time")
    fig.tight_layout()
    fig.savefig(OUT / "11_module_jitter_budget.png", dpi=120)
    print("wrote examples/output/11_module_jitter_budget.png")
