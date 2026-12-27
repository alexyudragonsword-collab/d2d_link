"""Example 15: a quarter-rate forwarded clock (``clocking.scheme: forwarded_qdr``).

UCIe forwards its clock on two wires, Phase-1 and Phase-2 (Hot Chips 2023
UCIe tutorial slide 57, ``ucie.forwarded_clock``). At rate/2 (DDR) they sit
at 90 / 270 degrees of the clock -- complements, both edges sampling, an
edge each UI. At rate/4 (QDR, 24 / 32 GT/s only, 4-way interleaved) they
sit at 45 / 135 degrees -- a quadrature pair. Their rising and falling edges
then land in turn at the centre of each UI (Phase-1 rising, Phase-2
rising, Phase-1 falling, Phase-2 falling), so the receiver again sees the
clock's phase once per UI, and the Tx PLL noise reaches the sampler
exactly as with DDR. What QDR adds is ``source: model``:

- **four sampling phases, not two.** The duty-cycle error still splits
  rising from falling edges; a quadrature skew q (``clocking.qdr_quadrature_ui``:
  the Phase-2 wire off its 90 degrees from Phase-1, from the Tx, the two
  wires' mismatch or the receiver) splits the Phase-1 edges from the
  Phase-2 ones. The lane samples at (-dcd - q, -dcd + q, dcd - q, dcd + q) / 2,
  each a quarter of the time: a bounded box like the PI step, so at the
  target BER (1e-15 at 32 GT/s since 0.17.0) it costs about its width.
- **the receiver phase generator's own jitter** (``clocking.qdr_phase_rj_s``,
  0.15.8): white per sampling edge, filtered by the tracker like the tree's.
- **the transmitter's errors are common to data and clock** and reach the
  sampler through the common-mode leak E (1 - rho G) at their own tone
  (0.19.2). A Tx duty-cycle error is (-, -, +, +) d/2 on the four edges, a
  tone at fs/4 where DDR's is at fs/2: the four phases come out unequal. A
  Tx I/Q error (``clocking.tx_qdr_quadrature_ui``) is (-, +, -, +) q/2, a
  tone at fs/2: behind x1's 30 ps tree it lands 1.67 times as large as the
  same skew at the receiver.

0.15.0 to 0.18.8 read QDR as one clock with an edge every 2 UI and the
phase interpolated between: cos^2(pi f / fs) of the clock's phase plus an
image from fs/2 - f; before 0.19.0 that read x1 as 334.2 fs / 0.798 UI,
better than DDR -- a gain the public slide does not support.

Every point is a dataclass replace of a bundled config.
"""

import dataclasses

from _common import CONFIGS
from d2d_link.clock.forwarded import ForwardedClock
from d2d_link.config import load_config
from d2d_link.engine import run_link

R = dataclasses.replace


def schemed(cfg, scheme, q=0.0):
    return R(cfg, clocking=R(cfg.clocking, scheme=scheme, qdr_quadrature_ui=q))


print(f"{'config':<26s} {'scheme':<14s} {'Tx leak [fs]':>12s} {'residual [fs]':>13s} {'eye [UI]':>9s} "
      f"{'eye [mV]':>9s} {'link':>5s}")
for name in ("standard_32g_x1", "standard_32g_x16_module"):
    cfg = load_config(CONFIGS / f"{name}.yaml")
    for scheme in ("forwarded_ddr", "forwarded_qdr"):
        c = schemed(cfg, scheme)
        b = ForwardedClock(c).budget()
        r = run_link(c)
        print(f"{name:<26s} {scheme:<14s} {1e15 * b.common_leak_s:12.1f} {1e15 * b.total_s:13.1f} "
              f"{r.worst.eye_width_ui:9.4f} "
              f"{1e3 * r.worst.eye_height_v:9.1f} {'PASS' if r.passes else 'FAIL':>5s}")
print("  the two quadrature wires give an edge each UI: without a skew or the generator's own jitter the"
      " quarter-rate clock carries the Tx PLL noise to the sampler exactly as the half-rate one does\n")

x1 = load_config(CONFIGS / "standard_32g_x1.yaml")
print("quadrature skew of the two clock wires (x1, forwarded_qdr):")
print(f"{'q [UI]':>7s} {'offsets [UI]':>32s} {'eye [UI]':>9s} {'cost [UI]':>10s} {'link':>5s}")
base = None
for q in (0.0, 0.01, 0.02, 0.04, 0.06):
    c = schemed(x1, "forwarded_qdr", q)
    r = run_link(c)
    base = r.worst.eye_width_ui if base is None else base
    offs = ", ".join(f"{o:+.3f}" for o in ForwardedClock(c).sampling_offsets_ui())
    print(f"{q:7.2f} {offs:>32s} {r.worst.eye_width_ui:9.4f} {base - r.worst.eye_width_ui:10.4f} {'PASS' if r.passes else 'FAIL':>5s}")
print("  a box of total width q costs about q of eye width at the target BER (the phases are bounded, not Gaussian)\n")

print("the receiver phase generator's own white jitter (x1, forwarded_qdr, q = 0; 0.15.8):")
print(f"{'RJ [fs]':>8s} {'residual [fs]':>13s} {'eye [UI]':>9s} {'link':>5s}")
for rj in (0.0, 100e-15, 200e-15):
    c = R(x1, clocking=R(x1.clocking, scheme="forwarded_qdr", qdr_phase_rj_s=rj))
    r = run_link(c)
    print(f"{1e15 * rj:8.0f} {1e15 * ForwardedClock(c).budget().total_s:13.1f} {r.worst.eye_width_ui:9.4f} {'PASS' if r.passes else 'FAIL':>5s}")
print("  white per edge like the receive tree's jitter: it adds in power to the residual")

print("\nthe transmitter's errors, common to data and clock (x1; 0.19.2):")
print(f"{'error':<22s} {'scheme':<14s} {'offsets [UI]':>36s} {'eye [UI]':>9s} {'link':>5s}")
for label, scheme, kw in (("Tx duty cycle 0.04 UI", "forwarded_ddr", dict(tx_dcd_ui=0.04)),
                          ("Tx duty cycle 0.04 UI", "forwarded_qdr", dict(tx_dcd_ui=0.04)),
                          ("Tx I/Q error 0.02 UI", "forwarded_qdr", dict(tx_qdr_quadrature_ui=0.02)),
                          ("Tx I/Q error 0.06 UI", "forwarded_qdr", dict(tx_qdr_quadrature_ui=0.06))):
    c = R(x1, clocking=R(x1.clocking, scheme=scheme, **kw))
    r = run_link(c)
    offs = ", ".join(f"{o:+.4f}" for o in ForwardedClock(c).sampling_offsets_ui())
    print(f"{label:<22s} {scheme:<14s} {offs:>36s} {r.worst.eye_width_ui:9.4f} {'PASS' if r.passes else 'FAIL':>5s}")
print("  through the leak E (1 - rho G) at the error's tone: fs/2 for DDR's duty cycle and for the I/Q error, fs/4 for"
      " QDR's duty cycle (unequal phases); an ideal tree would carry all of them and leave nothing")
