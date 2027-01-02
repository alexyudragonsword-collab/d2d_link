"""Example 02: channel length sweep to the reach limit of the standard package.

The milestone link with its analytic lossy line swept from 5 mm out past the
table's reach. For every length the statistical engine reports the insertion
loss, the eye height and width at the target BER (1e-15 at 32 GT/s since 0.17.0;
1e-27 before) and the BER at the eye centre;
the reach is the last length at which the eye still clears both eye-mask
targets and the BER target -- found in 1 mm steps between the last 5 mm row
that passes and the first that fails (until 0.20.2 the 5 mm row itself was
reported: 40 mm where the link reaches 44). It is compared with the table's figure for the
package (``standard.reach_mm``, source: spec since 0.16.1) -- a factor of two either way
means the model or the targets are wrong, and cairn/LOG.md must say which.
"""

import dataclasses

import numpy as np

from _common import CONFIGS, OUT, plt_or_none
from d2d_link.config import load_config
from d2d_link.engine import run_statistical
from d2d_link.spec import survey

cfg = load_config(CONFIGS / "standard_32g_x1.yaml")
lengths = np.arange(5.0, 65.0, 5.0)
reach = survey("reach_mm", cfg.package.kind)

print(f"{cfg.package.kind} package, {cfg.data_rate_gtps:g} GT/s; table reach {reach.value:g} {reach.unit} "
      f"(source: {reach.source}; {reach.section or reach.cite})")
print(f"{'length [mm]':>11s} {'IL@Nyq [dB]':>12s} {'eye height [mV]':>16s} {'eye width [UI]':>15s} "
      f"{'log10 BER':>14s} {'margin EH [mV]':>15s} {'pass':>5s}")
last_pass = None
rows = []


def row(L: float) -> bool:
    c = dataclasses.replace(cfg, channel=dataclasses.replace(cfg.channel, length_mm=float(L)))
    s = run_statistical(c)
    rows.append((L, s.extras["insertion_loss_nyquist_db"], s.eye_height_v, s.eye_width_ui, s.ber, s.passes))
    print(f"{L:11.0f} {s.extras['insertion_loss_nyquist_db']:12.2f} {1e3 * s.eye_height_v:16.1f} "
          f"{s.eye_width_ui:15.3f} {s.log10_ber:14.1f} {s.eye_height_margin_mv:15.1f} {'yes' if s.passes else 'no':>5s}")
    return s.passes


for L in lengths:
    if row(L):
        last_pass = L
step = float(lengths[1] - lengths[0])
if last_pass is not None and last_pass < lengths[-1]:
    # the 5 mm grid brackets the reach; the number is read in 1 mm steps inside the bracket
    print(f"in 1 mm steps between {last_pass:.0f} and {last_pass + step:.0f} mm:")
    for L in np.arange(last_pass + 1.0, last_pass + step, 1.0):
        if not row(L):
            break
        last_pass = L
    rows.sort()

targets = run_statistical(cfg).targets
eh_t, ber_t = targets["eye_height_mv"], targets["ber"]
if last_pass is None:
    # since 0.13.0 the clock tree, not the line, fails the link at every
    # length: the PLL's floor held to fs/2 leaks through the 30 ps tree. The
    # channel's own reach is the same sweep with an ideal tree (no leak).
    ideal = dataclasses.replace(cfg, clocking=dataclasses.replace(cfg.clocking, tree_delay_ps=0.0, tree_bw_hz=None))
    chan_pass, w_ideal = None, {}
    for L in lengths:
        s = run_statistical(dataclasses.replace(ideal, channel=dataclasses.replace(ideal.channel, length_mm=float(L))))
        w_ideal[L] = s.eye_width_ui
        if s.passes:
            chan_pass = L
    w5 = rows[0][3]
    print(f"\nno length passes: at {lengths[0]:.0f} mm the eye is {w5:.3f} UI already -- the clock tree "
          f"(tree delay {cfg.clocking.tree_delay_ps:g} ps) fails the {targets['eye_width_ui'][0]:g} UI target on its own")
    if chan_pass is None:
        print("with an ideal tree no length passes either")
    else:
        ratio = chan_pass / reach.value
        print(f"with an ideal tree (no common-mode leak) the channel's reach is {chan_pass:.0f} mm "
              f"(eye width {w_ideal[chan_pass]:.3f} UI); table reach {reach.value:g} mm -> ratio {ratio:.2f}x"
              + ("  (within 2x)" if 0.5 <= ratio <= 2.0 else "  (MORE THAN 2x APART: see cairn/LOG.md)"))
else:
    ratio = last_pass / reach.value
    print(f"\nmodel reach: {last_pass:.0f} mm is the last length that clears eye height "
          f"{eh_t[0]:g} mV (source: {eh_t[1]}), eye width and BER {ber_t[0]:.0e} (source: {ber_t[1]}); "
          f"table reach {reach.value:g} mm -> ratio {ratio:.2f}x"
          + ("  (within 2x)" if 0.5 <= ratio <= 2.0 else "  (MORE THAN 2x APART: see cairn/LOG.md)"))

plt = plt_or_none()
if plt is not None:
    fig, ax1 = plt.subplots(figsize=(7, 4.2))
    ax1.plot([r[0] for r in rows], [1e3 * r[2] for r in rows], "o-", label="eye height at the target BER [mV]")
    ax1.axhline(eh_t[0], color="C0", ls="--", lw=0.8, label=f"target {eh_t[0]:g} mV (source: {eh_t[1]})")
    ax1.axvline(reach.value, color="gray", ls=":", lw=0.8, label=f"table reach {reach.value:g} mm")
    ax1.set_xlabel("length [mm]")
    ax1.set_ylabel("eye height [mV]")
    ax2 = ax1.twinx()
    ax2.plot([r[0] for r in rows], [r[3] for r in rows], "s-", color="C1", label="eye width [UI]")
    ax2.set_ylabel("eye width [UI]")
    ax1.legend(loc="upper right", fontsize=8)
    ax2.legend(loc="lower left", fontsize=8)
    ax1.set_title("standard package, 32 GT/s: reach sweep")
    fig.tight_layout()
    path = OUT / "02_reach_sweep.png"
    fig.savefig(path, dpi=120)
    print(f"wrote {path}")
