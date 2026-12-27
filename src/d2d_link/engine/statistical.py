"""Statistical BER engine -- the primary engine (invariant #3).

A raw BER of 1e-27 is one error in 10^27 bits; no time-domain run reaches
it. Under LTI + stationary Gaussian noise the sampled-value distribution is
exact without one: for a sent +1 the sample is

    main cursor + sum_k c_k b_k + noise,      b_k in {-1, +1} equiprobable

so the error probability at threshold v is the ISI distribution averaged
against Gaussian tails. The ISI distribution is built *exactly* on a
voltage grid of bin ``sim.stat_isi_bin_v`` by shift-and-add: every cursor
(the lane's own and the neighbour lanes' crosstalk cursors alike) splits the
distribution into two half-weight copies shifted by +-c_k, a fractional
shift shared linearly between the two nearest bins. No cursor is dropped,
none is folded into a Gaussian variance: the earlier "enumerate the largest
M, Gaussian for the rest" never converged in M once hundreds of crosstalk
cursors competed for 12 places (eye width 0.613 / 0.671 / 0.683 UI at
M = 8 / 12 / 16). The only approximation is the bin, and halving it is the
convergence check (``tests/test_statistical.py``).

Tails are evaluated analytically in the log domain (``log_ndtr`` summed
with ``logsumexp``), never through an FFT convolution, which cannot see
below ~1e-16 of its peak -- the reason this engine reports 1e-27 and a
binned StatEye cannot -- and never through ``erfc`` in linear float, which
underflows to exactly 0.0 below 1e-308 and made every lane of a 1e-27 link
look equally perfect. ``log10_ber`` is the primary number; ``ber`` is its
antilog.

Sampling jitter enters on the phase axis: the residual the forwarded-clock
model leaves (``clock/forwarded.py``, closed form) is a Gaussian on the
sampling instant, so the BER at a phase is the quadrature average of the
jitter-free BER over neighbouring phases, cursors re-read from the pulse
there. A DDR duty-cycle error is two sampling phases averaged. Both are
exactly what the time engine does with its per-symbol timing offsets.

Outputs per lane: the bathtub, the sampling phase (the middle of the
opening at the target BER unless the config fixes one -- the per-lane
tracker centres the eye), the BER there, and the eye height and width at
the target BER by bisection on the same tail sums. The eye width is capped
at 1 UI (a symbol's eye cannot be wider than its symbol; a wider reading is
the band edge's Gibbs ripple on a short, unfiltered line) and the cap is
flagged in ``extras["eye_width_clipped"]``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.special import erfc, log_ndtr

from ..channel.model import LinkResponse, link_response, noise_shaping_gain
from ..clock.forwarded import ForwardedClock, JitterBudget
from ..config.schema import LinkConfig
from ..spec import all_entries, survey_tiered

SQRT2 = math.sqrt(2.0)
LN10 = math.log(10.0)


def qfunc(x):
    return 0.5 * erfc(np.asarray(x, dtype=np.float64) / SQRT2)


def _logsumexp(a: np.ndarray, axis: int | None = None) -> np.ndarray | float:
    """log(sum(exp(a))) without scipy's per-call overhead (this engine calls
    it tens of thousands of times on short arrays); all-(-inf) rows give -inf.
    Callers hold the ``errstate`` (log of 0): one context per tail, not two."""
    a = np.asarray(a, dtype=np.float64)
    if axis is None:
        m = float(np.max(a))
        if not math.isfinite(m):
            m = 0.0
        return float(np.log(np.sum(np.exp(a - m))) + m)
    m = np.max(a, axis=axis, keepdims=True)
    m = np.where(np.isfinite(m), m, 0.0)
    out = np.log(np.sum(np.exp(a - m), axis=axis, keepdims=True)) + m
    return out.reshape(-1)


TARGET_KEYS = (("ber", "raw_ber_target"), ("eye_height_mv", "rx_eye_height_mv"), ("eye_width_ui", "rx_eye_width_ui"))


def target_keys(cfg: LinkConfig) -> dict:
    """Where each target came from: ``"config"`` or the spec-table key that
    answered the tiered lookup for this package and data rate
    (``spec.survey_tiered``: ``standard.rx_eye_width_ui@32`` before
    ``rx_eye_width_ui``). Since 0.13.5; the survey's eye mask is untiered."""
    out = {}
    for name, key in TARGET_KEYS:
        out[name] = ("config" if getattr(cfg.target, name) is not None
                     else survey_tiered(key, cfg.package.kind, cfg.data_rate_gtps).key)
    return out


_OFF_TABLE_WARNED: set = set()


def off_table_rate(cfg: LinkConfig) -> bool:
    """True when the eye-width target comes from the plain fallback entry at
    a data rate that is neither in the survey's rate list nor in a rate tier
    (the fallback's source states it for 4-16 GT/s only). A rate inside a
    range tier (28 GT/s in ``@24-32``) or a package's own entry is covered by
    that entry's source; a configured target is the config's claim. The
    report carries this flag (``targets.eye_width_ui.off_table``, 0.15.6)."""
    if cfg.target.eye_width_ui is not None:
        return False
    rate = float(cfg.data_rate_gtps)
    rates = [float(r) for r in survey_tiered("data_rates_gtps").value]
    key = survey_tiered("rx_eye_width_ui", cfg.package.kind, rate).key
    return "@" not in key and "." not in key and not any(abs(rate - r) < 1e-9 for r in rates)


def off_table_ber(cfg: LinkConfig) -> bool:
    """True when the raw BER target comes from the plain ``raw_ber_target``
    (1e-27) although the table tiers the BER by package and rate
    (``<package>.raw_ber_target@<rate>``, 0.17.0) and none of the tiers
    covers this rate: the plain entry's source states 1e-27 for the low
    rates only, so 28 GT/s between two 1e-15 rates is judged at 1e-27
    without the table saying so (spec_sources' review of issue #2; 0.17.1).
    No public text gives a raw BER between the listed rates -- 28 GT/s is not
    a UCIe data rate at all -- so the fallback stays (spec_sources#22,
    closed "not added"; the warning says so since 0.17.2)."""
    if cfg.target.ber is not None:
        return False
    pkg = cfg.package.kind
    key = survey_tiered("raw_ber_target", pkg, cfg.data_rate_gtps).key
    return key == "raw_ber_target" and any(k.startswith(f"{pkg}.raw_ber_target@") for k in all_entries())


def off_table_targets(cfg: LinkConfig) -> dict[str, bool]:
    """Per target: whether it fell back to an entry that does not state it
    for this rate (the report's ``targets.<name>.off_table``)."""
    return {"ber": off_table_ber(cfg), "eye_height_mv": False, "eye_width_ui": off_table_rate(cfg)}


# The data rates whose clock-frequency row lists a quarter-rate clock beside
# the half-rate one: the tutorial's slide 57 table as ``ucie.forwarded_clock``
# quotes it ("32 | 16, 8; 24 | 12, 6", one frequency for every other rate).
# The entry's value is text, so the two rates are written here and
# ``tests/test_verdicts.py`` holds them to the quote.
QUARTER_RATE_GTPS = (24.0, 32.0)


def off_table_qdr(cfg: LinkConfig) -> bool:
    """A quarter-rate clock at a data rate the source does not list one for."""
    return cfg.clocking.scheme == "forwarded_qdr" and float(cfg.data_rate_gtps) not in QUARTER_RATE_GTPS


def _warn_off_table_rate(cfg: LinkConfig) -> None:
    """Warn once per rate, package and clock scheme per process when a target
    falls back off the table (eye width 0.14.5; raw BER 0.17.1) or the clock
    scheme is one the source does not list at this rate (0.19.2)."""
    rate, pkg = float(cfg.data_rate_gtps), cfg.package.kind
    seen = (rate, pkg, cfg.clocking.scheme)
    if seen in _OFF_TABLE_WARNED:
        return
    parts = []
    if off_table_qdr(cfg):
        parts.append(f"clocking.scheme forwarded_qdr at {rate:g} GT/s: the public UCIe text lists the quarter-rate clock "
                     f"at {' and '.join(f'{r:g}' for r in QUARTER_RATE_GTPS)} GT/s only (ucie.forwarded_clock, tutorial "
                     f"slide 57); the model runs it at any rate")
    if off_table_rate(cfg):
        key = survey_tiered("rx_eye_width_ui", pkg, rate).key
        rates = [float(r) for r in survey_tiered("data_rates_gtps").value]
        parts.append(f"{rate:g} GT/s is neither in the survey's rate list {rates} nor in a rate tier: the eye-width "
                     f"target falls back to {key!r}, whose source does not state it for this rate")
    if off_table_ber(cfg):
        rates = [float(r) for r in survey_tiered("data_rates_gtps").value]
        plain = survey_tiered("raw_ber_target", pkg, rate)
        parts.append(f"{rate:g} GT/s is not one of UCIe's data rates {rates}, so it is in none of the {pkg} package's "
                     f"raw-BER tiers: the BER target falls back to 'raw_ber_target' = {float(plain.value):g}, which the "
                     f"rate x package table states for the low rates only; no public text gives a raw BER between the "
                     f"listed rates (spec_sources#22)")
    if parts:
        _OFF_TABLE_WARNED.add(seen)
        import warnings

        warnings.warn("; ".join(parts), stacklevel=3)


def resolved_targets(cfg: LinkConfig) -> dict:
    """The BER / eye targets: the config's own values where set, else the
    spec table's most specific entry for this package and data rate, each
    with its source (``target_keys`` names the entry)."""
    t = cfg.target
    out = {}
    _warn_off_table_rate(cfg)
    for name, key in TARGET_KEYS:
        v = getattr(t, name)
        if v is not None:
            out[name] = (float(v), "config")
        else:
            s = survey_tiered(key, cfg.package.kind, cfg.data_rate_gtps)
            out[name] = (float(s.value), s.source)
    return out


@dataclass
class IsiModel:
    """The ISI of one phase: its exact distribution on a voltage grid."""

    main: float
    grid_v: np.ndarray          # bin centres [V], symmetric about 0, step ``bin_v``
    pmf: np.ndarray             # probability of each bin (sums to 1)
    bin_v: float
    n_cursors: int
    sigma_isi_v: float          # exact RMS of the ISI, sqrt(sum c_k^2)

    def __post_init__(self):
        keep = self.pmf > 0.0
        self.values_v = self.grid_v[keep]
        self.log_pmf = np.log(self.pmf[keep])


def _shift_add(p: np.ndarray, s: float) -> np.ndarray:
    """``p`` (odd length, centred) split into half-weight copies shifted by
    ``+-s`` bins; a fractional shift is shared linearly between the two
    nearest bins (mean exact, variance over by at most f(1-f) bin^2)."""
    a = abs(s)
    j = int(math.floor(a))
    f = a - j
    m = j + 1
    n = p.size
    q = np.zeros(n + 2 * m)
    half = 0.5 * (1.0 - f) * p
    if j == 0:
        # both half-weight copies land on the same bins: a + a is exact, so
        # this is bit for bit the two additions it replaces (most cursors of
        # a long tail are below one bin and take this path)
        q[m: m + n] = half + half
    else:
        q[m + j: m + j + n] = half           # onto zeros: an assignment is the addition, one pass fewer
        q[m - j: m - j + n] += half
    if f > 0.0:
        frac = 0.5 * f * p
        q[m + j + 1: m + j + 1 + n] += frac
        q[m - j - 1: m - j - 1 + n] += frac
    return q


def _sorted_cursors(cursors: np.ndarray, i_main: int, extra: np.ndarray | None) -> np.ndarray:
    """The interferers, largest first: the lane's own cursors without the
    main one and the neighbours' crosstalk cursors on the same footing."""
    c = np.delete(np.asarray(cursors, dtype=np.float64), i_main)
    if extra is not None and np.asarray(extra).size:
        c = np.concatenate([c, np.asarray(extra, dtype=np.float64)])
    return c[np.argsort(-np.abs(c), kind="stable")]


def small_kernels(smalls: list[np.ndarray], chunk: int = 16) -> list[np.ndarray]:
    """One kernel per entry of ``smalls`` (each the sub-bin shifts of one
    phase, in order): the product of the 3-tap kernels [f/2, 1-f, f/2].

    The chain of 480 ``np.convolve`` calls a module lane's tail took (6 us of
    overhead each, half of a module's run time before perf round II) is
    replaced by two cheaper stages: every phase's cursors are cut into
    chunks of ``chunk``, and the chunk kernels of *all* phases are built at
    once on one 2-D array (rows = chunks, 33 columns at the end; a step is
    three slice products and two sums -- perf round III batches the rows
    across the phases a bathtub needs, which cuts the Python overhead of the
    16 steps from once per model to once per batch); then each phase's
    chunk kernels are convolved together. A short last chunk is padded with
    f = 0, the identity kernel [0, 1, 0], whose zero taps are cut off
    afterwards. The products are the same, in another association, so the
    result agrees with the plain chain to the last few bits (3e-15
    relative), and a batch of one equals the single call bit for bit."""
    rows_of = []
    total = 0
    for sm in smalls:
        n = int(np.asarray(sm).size)
        r = -(-n // chunk) if n else 0
        rows_of.append((total, r, n))
        total += r
    kernels: list[np.ndarray] = [np.ones(1)] * len(smalls)
    if total == 0:
        return kernels
    F = np.zeros((total, chunk))
    for (start, r, n), sm in zip(rows_of, smalls):
        if n:
            F[start:start + r].flat[:n] = np.asarray(sm, dtype=np.float64)
    half_f, one_f = 0.5 * F, 1.0 - F
    k = np.ones((total, 1))
    for j in range(chunk):
        a = half_f[:, j][:, None]
        b = one_f[:, j][:, None]
        width = k.shape[1]
        out = np.empty((total, width + 2))
        # out[m] = (x[m-2] a + x[m-1] b) + x[m] a, x being zero outside its range
        out[:, 0] = k[:, 0] * a[:, 0]
        if width == 1:
            out[:, 1] = k[:, 0] * b[:, 0]
            out[:, 2] = k[:, 0] * a[:, 0]
        else:
            out[:, 1] = k[:, 0] * b[:, 0] + k[:, 1] * a[:, 0]
            if width > 2:
                out[:, 2:width] = (k[:, :-2] * a + k[:, 1:-1] * b) + k[:, 2:] * a
            out[:, width] = k[:, -2] * a[:, 0] + k[:, -1] * b[:, 0]
            out[:, width + 1] = k[:, -1] * a[:, 0]
        k = out
    for idx, (start, r, n) in enumerate(rows_of):
        if n == 0:
            continue
        pad = r * chunk - n
        kern = k[start]
        for q in range(1, r):
            row = k[start + q]
            if q == r - 1 and pad:
                row = row[pad: row.size - pad]
            kern = np.convolve(kern, row)
        if r == 1 and pad:
            kern = kern[pad: kern.size - pad]
        kernels[idx] = kern
    return kernels


def small_kernel(small: np.ndarray, chunk: int = 16) -> np.ndarray:
    """The kernel of one phase's sub-bin shifts (see ``small_kernels``)."""
    return small_kernels([small], chunk)[0]


def _assemble(cursors, i_main: int, bin_v: float, c: np.ndarray, kern: np.ndarray | None) -> IsiModel:
    """The small cursors' kernel first, then the big cursors' shift-add
    chain on top of it: the chain is a few slice additions per cursor
    whatever the array's length, while convolving the finished chain (2400
    bins) with the kernel (960 taps) cost 2.3 M multiply-adds per model, a
    third of a module's run before perf round II. Same distribution, the
    factors multiplied in another order (last bits)."""
    shifts = np.abs(c) / bin_v
    p = kern.copy() if kern is not None and kern.size > 1 else np.ones(1)
    for sk in shifts[shifts >= 1.0]:
        p = _shift_add(p, sk)
    half = (p.size - 1) // 2
    grid = (np.arange(p.size) - half) * bin_v
    return IsiModel(float(cursors[i_main]), grid, p, float(bin_v), int(c.size), float(math.sqrt(np.sum(c ** 2))))


def _small_shifts(c: np.ndarray, bin_v: float) -> np.ndarray:
    shifts = np.abs(c) / bin_v
    return shifts[(shifts < 1.0) & (shifts > 0.0)]


def isi_model(cursors: np.ndarray, i_main: int, bin_v: float, extra: np.ndarray | None = None) -> IsiModel:
    """``extra`` are further interferers with independent +-1 symbols (the
    neighbour lanes' crosstalk cursors): they join the ISI cursors in the
    distribution on the same footing. Cursors are added largest first so the
    distribution's support grows as late as possible; a cursor below one bin
    is the 3-tap kernel [f/2, 1-f, f/2] and the whole tail of them is one
    kernel (``small_kernel``) and one convolution."""
    c = _sorted_cursors(cursors, i_main, extra)
    small = _small_shifts(c, bin_v)
    return _assemble(cursors, i_main, bin_v, c, small_kernel(small) if small.size else None)


def isi_models(items: list[tuple], bin_v: float) -> list[IsiModel]:
    """``isi_model`` for many phases at once -- ``items`` are ``(cursors,
    i_main, extra)`` tuples; the sub-bin kernels are built in one batch."""
    sorted_c = [_sorted_cursors(c, i, e) for c, i, e in items]
    kerns = small_kernels([_small_shifts(c, bin_v) for c in sorted_c])
    return [_assemble(it[0], it[1], bin_v, c, k if k.size > 1 else None) for it, c, k in zip(items, sorted_c, kerns)]


def log10_tail(m: IsiModel, sigma_noise: float, v) -> np.ndarray | float:
    """log10 P(sample < v | +1 sent) with Gaussian noise ``sigma_noise`` at
    the sampler; ``v`` may be an array of thresholds."""
    if isinstance(v, (float, int)):
        # the scalar path (the eye-height bisection calls it ~12k times per
        # lane): the same arithmetic as the array path, one row, no reshapes
        x = (float(v) - m.main) - m.values_v
        with np.errstate(divide="ignore"):
            if sigma_noise <= 0.0:
                terms = np.where(x > 0.0, m.log_pmf, -np.inf)
            else:
                terms = m.log_pmf + log_ndtr(x / sigma_noise)
            return _logsumexp(terms) / LN10
    v = np.asarray(v, dtype=np.float64)
    scalar = v.ndim == 0
    v = np.atleast_1d(v)
    x = v[:, None] - m.main - m.values_v[None, :]
    with np.errstate(divide="ignore"):
        if sigma_noise <= 0.0:
            terms = np.where(x > 0.0, m.log_pmf[None, :], -np.inf)
        else:
            terms = m.log_pmf[None, :] + log_ndtr(x / sigma_noise)
        out = _logsumexp(terms, axis=1) / LN10
    return float(out[0]) if scalar else out


def tail_probability(m: IsiModel, sigma_noise: float, v: float) -> float:
    """P(sample < v | +1 sent) in linear scale (0.0 below 1e-308; use
    :func:`log10_tail` where that matters)."""
    return float(10.0 ** log10_tail(m, sigma_noise, v))


def _box_kernel(width: float, h: float) -> np.ndarray:
    """A uniform of ``width`` on the grid of step ``h``: 2M + 1 nodes, the
    interior ones weight 1 and the two end ones weight e in (0, 1], with M
    and e chosen so the kernel's variance is exactly width^2 / 12. A whole
    number of full-weight nodes (0.12) rounded 4.24 steps to 4 and gave 11 %
    more variance (x5's 1/64 UI step; third health check)."""
    v = width * width / 12.0
    m_f = 0.5 * width / h
    for m in sorted({max(1, int(round(m_f))), int(round(m_f)) + 1, max(1, int(round(m_f)) - 1)}):
        s = (m - 1) * m * (2 * m - 1) / 3.0                 # 2 sum_{k<m} k^2
        den = 2.0 * (m * m * h * h - v)
        if den <= 0.0:
            continue
        e = (v * (2 * m - 1) - h * h * s) / den
        if 0.0 < e <= 1.0:
            k = np.ones(2 * m + 1)
            k[0] = k[-1] = e
            return k
    return np.ones(2 * max(1, int(round(m_f))) + 1)          # unreachable for the grids jitter_quadrature builds


def jitter_quadrature(sigma_ui: float, phase_points: int, n_sigmas: float,
                      uniform_width_ui: float = 0.0,
                      sinusoid_amplitudes_ui: tuple[float, ...] = ()) -> tuple[np.ndarray, np.ndarray]:
    """Offsets [UI] and weights for E[f(phase + delta)], delta ~ N(0, sigma)
    convolved with a uniform of width ``uniform_width_ui`` (the phase
    interpolator's quantisation step; 0 = none) and with one arcsine density
    per entry of ``sinusoid_amplitudes_ui`` (a spur: a sinusoid of that peak
    amplitude sampled at a uniformly random phase lands on [-A, A] with
    density 1 / (pi sqrt(A^2 - x^2)); its bin masses are exact, asin
    differences, so the integrable edge singularities cost nothing).

    A trapezoid on a uniform grid rather than Gauss-Hermite: the integrand is
    the bathtub, a near step at the eye's edge, and a few Hermite nodes
    straddle it badly (2x on a jitter-dominated link). The step is a
    sub-multiple of the bathtub's grid, at most sigma/4, so the phases land
    on one fine grid and the ISI models are shared; the range is
    ``n_sigmas`` on each side, which must reach the target BER's tail
    (1e-27 is 10.8 sigma)."""
    base = 1.0 / phase_points
    # a spur far smaller than the Gaussian (or than the grid can resolve) is
    # not worth an arcsine kernel of its own: its A^2/2 joins the variance --
    # a profile's femtosecond spurs would otherwise force a grid a thousand
    # times finer than the eye needs
    explicit = tuple(float(a) for a in sinusoid_amplitudes_ui if a >= max(0.5 * sigma_ui, base / 64.0))
    absorbed = sum(0.5 * float(a) ** 2 for a in sinusoid_amplitudes_ui if 0.0 < a < max(0.5 * sigma_ui, base / 64.0))
    sigma_ui = math.sqrt(sigma_ui ** 2 + absorbed)
    spurs = explicit
    if sigma_ui <= 0.0 and uniform_width_ui <= 0.0 and not spurs:
        return np.zeros(1), np.ones(1)
    # the grid is never finer than base / 256: a kernel narrower than that
    # is a delta on the bathtub's scale, and the node count stays bounded
    finest = max(min([v for v in (sigma_ui / 4.0, uniform_width_ui / 8.0, *(a / 8.0 for a in spurs)) if v > 0.0]),
                 base / 256.0)
    q = max(1, int(math.ceil(base / finest)))
    h = base / q
    j = int(math.ceil((n_sigmas * sigma_ui + 0.5 * uniform_width_ui + sum(spurs)) / h)) + 2
    x = np.arange(-j, j + 1) * h
    w = np.exp(-0.5 * (x / sigma_ui) ** 2) if sigma_ui > 0.0 else (x == 0.0).astype(float)

    def centred(a, kern):
        full = np.convolve(a, kern)              # both odd-length and centred: keep the middle
        off = (full.size - a.size) // 2
        return full[off:off + a.size]

    if uniform_width_ui > 0.0:
        w = centred(w, _box_kernel(uniform_width_ui, h))
    for amp in spurs:
        m = int(math.ceil(amp / h)) + 1
        xa = np.arange(-m, m + 1) * h
        edges = np.clip(np.concatenate([xa - 0.5 * h, [xa[-1] + 0.5 * h]]) / amp, -1.0, 1.0)
        w = centred(w, np.diff(np.arcsin(edges)) / math.pi)
    return x, w / w.sum()


@dataclass
class StatResult:
    lane: int
    log10_ber: float
    phase_ui: float
    bathtub_phase_ui: np.ndarray
    bathtub_log10_ber: np.ndarray
    eye_height_v: float
    eye_width_ui: float
    target_ber: float
    sigma_noise_v: float
    sigma_jitter_s: float
    jitter: JitterBudget
    main_cursor_v: float
    cursors_v: np.ndarray
    i_main: int
    skew_residual_ui: float = 0.0
    sigma_sampling_s: float = 0.0   # what the sampler sees: the Gaussian budget and the PI step's uniform, in power
    targets: dict = field(default_factory=dict)
    extras: dict = field(default_factory=dict)

    @property
    def ber(self) -> float:
        """The antilog of ``log10_ber``: 0.0 below 1e-308, so compare
        ``log10_ber`` where lanes are ranked."""
        return float(10.0 ** self.log10_ber)

    @property
    def bathtub_ber(self) -> np.ndarray:
        with np.errstate(over="ignore", under="ignore"):
            return 10.0 ** self.bathtub_log10_ber

    @property
    def eye_height_margin_mv(self) -> float:
        return 1e3 * self.eye_height_v - self.targets["eye_height_mv"][0]

    @property
    def eye_width_margin_ui(self) -> float:
        return self.eye_width_ui - self.targets["eye_width_ui"][0]

    @property
    def margin(self) -> float:
        """The smaller of the two eye margins relative to its target (the
        number a module's worst lane is picked by): negative fails."""
        return min(self.eye_height_margin_mv / self.targets["eye_height_mv"][0],
                   self.eye_width_margin_ui / self.targets["eye_width_ui"][0])

    @property
    def passes(self) -> bool:
        return (self.log10_ber <= math.log10(self.target_ber) and self.eye_height_margin_mv >= 0.0
                and self.eye_width_margin_ui >= 0.0)

    def summary(self) -> str:
        eh = self.targets["eye_height_mv"]
        ew = self.targets["eye_width_ui"]
        clipped = " (clipped)" if self.extras.get("eye_width_clipped") else ""
        return (f"lane {self.lane}: BER 10^{self.log10_ber:.1f} at {self.phase_ui:+.4f} UI | "
                f"eye {1e3 * self.eye_height_v:.1f} mV / {self.eye_width_ui:.3f} UI{clipped} at {self.target_ber:.0e} "
                f"(targets {eh[0]:g} mV source: {eh[1]}, {ew[0]:g} UI source: {ew[1]}) | "
                f"jitter {1e15 * self.sigma_jitter_s:.1f} fs"
                + (f" (+ PI step: {1e15 * self.sigma_sampling_s:.1f} fs at the sampler)"
                   if self.sigma_sampling_s > self.sigma_jitter_s else "")
                + f", noise {1e3 * self.sigma_noise_v:.2f} mV")


def warn_base_response(cfg: LinkConfig) -> None:
    """A single-lane entry point (``run_statistical``, ``StatisticalEngine``,
    ``run_time``) handed no response on a config whose lanes see behavioural
    crosstalk: it reads the line without its neighbours' cos factor (and
    without aggressors unless given). ``run_link`` builds the per-lane
    response; a direct caller passes ``channel.model.lane_response`` (0.14.7)."""
    if cfg.channel.xtalk in ("fext", "coupled") and cfg.lanes.count + cfg.lanes.spare_count > 1:
        import warnings

        warnings.warn("single-lane engine on a multi-lane config with behavioural crosstalk and no response given: the "
                      "victim's through lacks its coupled lines' cos factor; use run_link, or pass "
                      "lane_response(cfg, link_response(cfg), coupled_lines(cfg, physical_lane))", stacklevel=3)


class StatisticalEngine:
    """The engine bound to one config and one pulse response."""

    def __init__(self, cfg: LinkConfig, resp: LinkResponse | None = None,
                 clock: ForwardedClock | None = None, aggressors: tuple = ()):
        """``aggressors`` are ``(neighbour distance, relative skew [UI])`` pairs
        for the active lanes whose crosstalk lands on this one."""
        self.cfg = cfg
        if resp is None:
            warn_base_response(cfg)
        self.resp = resp if resp is not None else link_response(cfg)
        self.clock = clock if clock is not None else ForwardedClock(cfg)
        self.aggressors = tuple(aggressors)
        self.budget = self.clock.budget()
        self.sigma_j_ui = self.budget.gaussian_s / cfg.ui          # the Gaussian part; spurs are arcsine terms
        self.spurs_ui = tuple(a / cfg.ui for a in self.clock.spur_amplitudes_s())
        self.quant_ui = cfg.pi_step_ui if self.clock.alpha > 0.0 else 0.0
        self.dcd_ui = self.clock.sampling_dcd_ui()
        self.offsets_ui = self.clock.sampling_offsets_ui()     # DDR odd / even, QDR four phases (0.15.0)
        self.nodes, self.weights = jitter_quadrature(self.sigma_j_ui, cfg.sim.stat_phase_points,
                                                     cfg.sim.stat_jitter_sigmas, self.quant_ui, self.spurs_ui)
        self.bin_v = cfg.sim.stat_isi_bin_v
        self.noise_gain = noise_shaping_gain(cfg)          # 1 unless rx.noise_at: input
        self.sigma_n = cfg.rx.noise_rms_v * self.noise_gain
        self.vref = cfg.rx.vref_offset_v
        self._models: dict[float, IsiModel] = {}
        self._tails: dict[tuple[float, float, float], np.ndarray] = {}
        self.max_cached_models = 50_000       # ~1300 bins x 50k models ~ 1 GB: the cache is cleared beyond it

    # ----------------------------------------------------------- pieces
    def model_at(self, phase_ui: float) -> IsiModel:
        key = round(phase_ui * 1e9)
        m = self._models.get(key)
        if m is None:
            if len(self._models) >= self.max_cached_models:
                self._models.clear()
                self._tails.clear()
            c, i_main = self.resp.cursors(phase_ui)
            extra = [self.resp.xtalk_cursors(d, phase_ui, skew) for d, skew in self.aggressors]
            extra = np.concatenate(extra) if extra else None
            m = self._models[key] = isi_model(c, i_main, self.bin_v, extra)
        return m

    def sampling_phases(self, phase_ui: float) -> list[tuple[float, float]]:
        """``(phase, weight)`` pairs the sampler really lands on: the jitter
        quadrature's offsets, split again by the clock phases' offsets (DDR's
        duty-cycle pair, QDR's four)."""
        offs = self.offsets_ui
        out = []
        for x, w in zip(self.nodes, self.weights):
            for d in offs:
                out.append((phase_ui + x + d, w / len(offs)))
        return out

    @staticmethod
    def _log10_mix(log10_terms: list[float], weights: list[float]) -> float:
        """log10 of sum_i w_i 10^t_i."""
        t = np.asarray(log10_terms, dtype=np.float64) * LN10
        with np.errstate(divide="ignore"):
            return float(_logsumexp(t + np.log(np.asarray(weights, dtype=np.float64))) / LN10)

    def log10_error_probability(self, phase_ui: float, v_threshold: float | None = None) -> float:
        """log10 BER at ``phase_ui`` (relative to the pulse's reference
        sample), both symbols averaged."""
        v = self.vref if v_threshold is None else v_threshold
        terms, weights = [], []
        for ph, w in self.sampling_phases(phase_ui):
            # +1 sent and read below v; -1 sent and read above v (mirror: +1
            # below -v). The jitter offsets of neighbouring bathtub phases
            # land on the same fine grid, so the pair is cached per model --
            # and per noise, which the examples' bisections change in place.
            key = (round(ph * 1e9), v, self.sigma_n)
            lt = self._tails.get(key)
            if lt is None:
                lt = self._tails[key] = log10_tail(self.model_at(ph), self.sigma_n, np.array([v, -v]))
            terms.extend(lt.tolist())
            weights.extend([0.5 * w, 0.5 * w])
        return self._log10_mix(terms, weights)

    def error_probability(self, phase_ui: float, v_threshold: float | None = None) -> float:
        """BER at ``phase_ui`` in linear scale (see :meth:`log10_error_probability`)."""
        return float(10.0 ** self.log10_error_probability(phase_ui, v_threshold))

    def half_eye(self, phase_ui: float, target: float, side: int) -> float:
        """Half eye height on one side of the threshold at the target BER:
        the h with P(+1 sample < vref + h) = target (side +1) or
        P(-1 sample > vref - h) = target (side -1), by bisection."""
        phases = self.sampling_phases(phase_ui)
        weights = [w for _, w in phases]
        lt = math.log10(target)

        def log_tail(h):
            v = side * self.vref + h   # the -1 side mirrors onto the +1 distribution
            return self._log10_mix([log10_tail(self.model_at(ph), self.sigma_n, v) for ph, _ in phases], weights)

        lo, hi = 0.0, abs(self.model_at(phase_ui).main) * 1.5 + 10 * self.sigma_n
        f_lo = log_tail(lo)
        if f_lo > lt:
            return 0.0
        return self._solve_half_eye(log_tail, lo, hi, f_lo, lt)

    @staticmethod
    def _solve_half_eye(log_tail, lo: float, hi: float, f_lo: float, lt: float, tol_v: float = 1e-7,
                        max_steps: int = 40) -> float:
        """The h in [lo, hi] with log_tail(h) = lt, log_tail increasing from
        f_lo <= lt at lo to ~0 at hi. A Gaussian tail is quadratic in h in
        log, so g(h) = sqrt(-log_tail(h)) is close to linear and a
        safeguarded regula falsi (Illinois) on g reaches 0.1 uV in ~6
        evaluations where the phase 1-6 bisection spent 60 (and stopped at
        an arbitrary 2^-60 of the range). Each evaluation is one tail per
        jitter node; ISI leaves g slightly curved, which the safeguard
        absorbs. 0.1 uV is far inside the ISI bin (50 uV) and the eye
        height's print precision (0.1 mV)."""
        def g(v: float) -> float:
            return math.sqrt(max(-v, 0.0))

        target = g(lt)
        a, b = lo, hi
        ga = g(f_lo) - target                 # > 0 (deeper than the target) at the inside
        gb = g(log_tail(hi)) - target         # <= 0 at the outside
        if gb > 0.0:
            return hi
        side = 0
        for _ in range(max_steps):
            if b - a <= tol_v:
                break
            c = (a * gb - b * ga) / (gb - ga)
            if not (a < c < b):
                c = 0.5 * (a + b)
            gc = g(log_tail(c)) - target
            if gc > 0.0:
                a, ga = c, gc
                if side == -1:
                    gb *= 0.5
                side = -1
            else:
                b, gb = c, gc
                if side == +1:
                    ga *= 0.5
                side = +1
        return a

    def prefetch(self, phases) -> int:
        """Build the ISI models of every sampling phase a bathtub over
        ``phases`` reads (the phases times the jitter nodes) that the cache
        lacks, in one batch (``isi_models``: the sub-bin kernels of all of
        them on one 2-D array); returns how many were built. The models are
        the ones ``model_at`` would build one by one, bit for bit."""
        todo: dict[int, float] = {}
        for p in np.atleast_1d(phases):
            for ph, _w in self.sampling_phases(float(p)):
                key = round(ph * 1e9)
                if key not in self._models and key not in todo:
                    todo[key] = ph
        if not todo:
            return 0
        if len(self._models) + len(todo) >= self.max_cached_models:
            self._models.clear()
            self._tails.clear()
        items = []
        for ph in todo.values():
            c, i_main = self.resp.cursors(ph)
            extra = [self.resp.xtalk_cursors(d, ph, skew) for d, skew in self.aggressors]
            items.append((c, i_main, np.concatenate(extra) if extra else None))
        for key, m in zip(todo, isi_models(items, self.bin_v)):
            self._models[key] = m
        return len(todo)

    def bathtub(self, lo: float = -0.5, hi: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
        """``(phases, log10 BER)`` on ``sim.stat_phase_points`` phases per UI."""
        n = int(round(self.cfg.sim.stat_phase_points * (hi - lo)))
        phases = np.linspace(lo, hi, n + 1)
        self.prefetch(phases)
        ber = np.array([self.log10_error_probability(p) for p in phases])
        return phases, ber

    def bathtub_around_the_eye(self, target: float, *others: float) -> tuple[np.ndarray, np.ndarray]:
        """The bathtub over [-0.5, 0.5] UI from the reference sample, extended
        by half a UI on a side where the opening at ``target`` (or at any of
        ``others`` -- the training BER's wider opening, phase 9b: read inside
        a window it overflowed, training centred 0.015 UI off on a 2 mm line)
        reaches the window's edge. At most one extension per side."""
        lo, hi = -0.5, 0.5
        phases, ber = self.bathtub(lo, hi)
        for _ in range(2):
            regions = [r for r in (self.eye_region(phases, ber, t) for t in (target, *others)) if r is not None]
            if not regions:
                break
            left = min(r[0] for r in regions)
            right = max(r[1] for r in regions)
            grow_lo = left <= phases[0] + 1e-12
            grow_hi = right >= phases[-1] - 1e-12
            if not (grow_lo or grow_hi):
                break
            if grow_lo:
                lo -= 0.5
            if grow_hi:
                hi += 0.5
            phases, ber = self.bathtub(lo, hi)
        return phases, ber

    @property
    def fine_step_ui(self) -> float:
        """The jitter quadrature's grid step: every phase the bathtub's nodes
        land on is a multiple of it, so an evaluation at such a phase finds
        all its ISI models in the cache."""
        return float(self.nodes[1] - self.nodes[0]) if self.nodes.size > 1 else 1.0 / self.cfg.sim.stat_phase_points

    def eye_edge(self, inside: float, outside: float, target: float, tol_ui: float = 1e-5,
                 max_steps: int = 24, refine_steps: int = 1) -> float:
        """The phase between ``inside`` (BER <= target) and ``outside`` (BER >
        target) where the BER crosses ``target``, found on the real bathtub.
        Interpolating between two bathtub grid points put the edge at the
        mercy of the outer point, which can sit a hundred decades down where
        the number is set by the jitter kernel's outermost nodes: the eye
        width then moved with the grid and the kernel's reach (2e-3 UI on a
        16-point grid; phase 3).

        Two stages. First the bracket is closed to one step of the jitter
        quadrature's fine grid by bisection *on that grid*: those phases'
        ISI models are the ones the bathtub already built, so each
        evaluation costs tails only. Then ``refine_steps`` safeguarded
        regula-falsi (Illinois) steps in log BER off the grid, each building
        the ~50 models of its jitter nodes (~0.15 s; phase 3 spent ~10 such
        evaluations per lane, 1.8 s), and the edge is the log-linear
        interpolation inside the final bracket, which is a few 1e-3 UI wide
        with the curve close to linear in log BER across it: one refinement
        reproduces the phase 3 edge to ~1e-6 UI, none to ~1e-4."""
        lt = math.log10(target)
        a, b = inside, outside
        fa = self.log10_error_probability(a) - lt
        fb = self.log10_error_probability(b) - lt
        if fa > 0.0 or fb <= 0.0:
            return 0.5 * (a + b)
        h = self.fine_step_ui
        # bisection on the fine grid: the bracket is k steps wide, split at a grid phase
        for _ in range(max_steps):
            k = int(round(abs(b - a) / h))
            if k <= 1:
                break
            c = a + math.copysign((k // 2) * h, b - a)
            fc = self.log10_error_probability(c) - lt
            if fc <= 0.0:
                a, fa = c, fc
            else:
                b, fb = c, fc
        # a fine grid (jitter nodes at least four to a bathtub step) leaves a
        # bracket the curve is near-linear in log across: refine_steps is
        # enough. Without jitter the grid is the bathtub's own and a cliff of
        # hundreds of decades can sit inside one cell (a flat-topped pulse's
        # eye edge: 1.026 UI by interpolation against 0.994 by root finding):
        # then the regula falsi runs to tol_ui as in phase 3
        steps = refine_steps if h <= 0.25 / self.cfg.sim.stat_phase_points else max_steps
        side = 0
        for _ in range(steps):
            if abs(b - a) <= tol_ui:
                break
            c = (a * fb - b * fa) / (fb - fa)
            if not (min(a, b) < c < max(a, b)):
                c = 0.5 * (a + b)
            self.prefetch(c)                   # the off-grid phase's ~50 node models in one batch
            fc = self.log10_error_probability(c) - lt
            if fc <= 0.0:
                a, fa = c, fc
                if side == -1:
                    fb *= 0.5
                side = -1
            else:
                b, fb = c, fc
                if side == +1:
                    fa *= 0.5
                side = +1
        return (a * fb - b * fa) / (fb - fa) if fb != fa else 0.5 * (a + b)

    @staticmethod
    def eye_region(phases: np.ndarray, log10_ber: np.ndarray, target: float,
                   refine=None) -> tuple[float, float] | None:
        """The widest contiguous opening with BER <= target on the bathtub
        (given as log10); ties go to the opening centred nearest zero; None
        when the eye is closed at the target. The edges are interpolated in
        log BER between the bracketing grid points, or, with ``refine`` (an
        :meth:`eye_edge`-like callable), bisected on the real curve. The BER
        is *not* periodic in the phase -- it is the error rate of deciding
        *this* symbol, 0.5 one UI away where the neighbour's cursor is
        sampled -- so there is one opening, around this symbol's main cursor."""
        n = log10_ber.size
        lt = math.log10(target)
        lb = np.asarray(log10_ber, dtype=np.float64)
        ok = lb <= lt
        if not ok.any():
            return None
        lb = np.maximum(lb, -300.0)
        best = None
        i = 0
        while i < n:
            if not ok[i]:
                i += 1
                continue
            j = i
            while j + 1 < n and ok[j + 1]:
                j += 1
            if refine is not None:
                left = phases[i] if i == 0 else refine(float(phases[i]), float(phases[i - 1]), target)
                right = phases[j] if j == n - 1 else refine(float(phases[j]), float(phases[j + 1]), target)
            else:
                left = phases[i] if i == 0 else np.interp(lt, [lb[i], lb[i - 1]], [phases[i], phases[i - 1]])
                right = phases[j] if j == n - 1 else np.interp(lt, [lb[j], lb[j + 1]], [phases[j], phases[j + 1]])
            key = (-round(float(right - left), 12), abs(0.5 * float(left + right)))
            if best is None or key < best[0]:
                best = (key, float(left), float(right))
            i = j + 1
        return (best[1], best[2]) if best else None

    @staticmethod
    def centring_sigma_ui(phases: np.ndarray, log10_ber: np.ndarray, edges: tuple[float, float], p: float,
                          n_symbols: int) -> float:
        """The RMS error [UI] of an eye centre found by counting ``n_symbols``
        at each phase and taking the crossings of BER ``p``: at an edge the
        count is Poisson(N p), so the crossing moves by
        1 / (sqrt(N p) ln 10 |d log10 BER / dx|); the centre, half the sum of
        two independent edges, by half their quadrature sum."""
        slope = np.gradient(np.asarray(log10_ber, dtype=np.float64), np.asarray(phases, dtype=np.float64))
        sig = []
        for x in edges:
            s = abs(float(np.interp(x, phases, slope)))
            sig.append(1.0 / (math.sqrt(n_symbols * p) * math.log(10.0) * s) if s > 0.0 else float("inf"))
        return 0.5 * math.sqrt(sig[0] ** 2 + sig[1] ** 2)

    # ------------------------------------------------------------ run
    def run(self, lane: int = 0, skew_residual_ui: float = 0.0) -> StatResult:
        cfg = self.cfg
        targets = resolved_targets(cfg)
        target_ber = targets["ber"][0]
        phases, ber = self.bathtub_around_the_eye(target_ber, *(() if cfg.rx.training_ber is None else (cfg.rx.training_ber,)))
        i_min = int(np.argmin(ber))
        region = self.eye_region(phases, ber, target_ber, refine=self.eye_edge)
        if region is not None:
            left, right = region
            ew_raw = right - left
        else:
            left = right = float(phases[i_min])
            ew_raw = 0.0
        clipped = ew_raw > 1.0
        ew = 1.0 if clipped else ew_raw
        if ew > 0.0:
            # the eye-centring tracker: the middle of the opening at the target BER
            center = 0.5 * (left + right)
        else:
            center = float(phases[i_min])
        target_centre = center
        training_sigma = 0.0
        if cfg.rx.training_ber is not None and ew > 0.0:
            # link training centres the sampler between the edges it can see
            # at its own BER (phase 7): an asymmetric bathtub puts that
            # midpoint off the target opening's, and the lane spends eye
            # width on the offset like it does on a skew residual
            training = self.eye_region(phases, ber, cfg.rx.training_ber, refine=self.eye_edge)
            if training is not None:
                center = 0.5 * (training[0] + training[1])
                if cfg.rx.training_dwell_symbols is not None:
                    # the eye monitor counts N symbols per phase: each edge it finds is off by
                    # sqrt(N p) errors' worth, sigma = 1 / (sqrt(N p) ln10 |d log10 BER / dx|),
                    # and the centre by half their quadrature sum; the lane is judged
                    # training_sigmas of that toward its nearer edge (0.15.7)
                    training_sigma = self.centring_sigma_ui(phases, ber, training, cfg.rx.training_ber,
                                                            cfg.rx.training_dwell_symbols)
                    shift = cfg.rx.training_sigmas * training_sigma
                    center = center - shift if (center - left) <= (right - center) else center + shift
        if cfg.rx.sampling_phase_ui is not None:
            center = target_centre = cfg.rx.sampling_phase_ui
        phase = center + skew_residual_ui
        if ew > 0.0 and phase != target_centre:
            # a lane sampled off the eye's centre (a deskew residual, a
            # training offset) has only the symmetric opening around its own
            # sampling instant to spend: the same bathtub, read from where it
            # samples (a configured fixed phase is its own centre)
            ew = max(0.0, min(2.0 * (right - phase), 2.0 * (phase - left), ew))
        log_ber = self.log10_error_probability(phase)
        eh = self.half_eye(phase, target_ber, +1) + self.half_eye(phase, target_ber, -1)
        m = self.model_at(phase)
        c, i_main = self.resp.cursors(phase)
        return StatResult(
            lane=lane, log10_ber=log_ber, phase_ui=phase, bathtub_phase_ui=phases, bathtub_log10_ber=ber,
            eye_height_v=eh, eye_width_ui=ew, target_ber=target_ber,
            sigma_noise_v=self.sigma_n, sigma_jitter_s=self.budget.total_s, jitter=self.budget,
            main_cursor_v=m.main, cursors_v=c, i_main=i_main, skew_residual_ui=skew_residual_ui,
            sigma_sampling_s=math.sqrt(self.budget.total_s ** 2 + self.clock.quantisation_sigma_s() ** 2),
            targets=targets,
            extras={"sigma_isi_v": m.sigma_isi_v, "isi_bins": int(m.pmf.size), "isi_bin_v": m.bin_v,
                    "n_cursors": m.n_cursors, "n_aggressors": len(self.aggressors),
                    "xtalk_rms_v": float(math.sqrt(sum(float(np.sum(self.resp.xtalk_cursors(d, phase, sk) ** 2))
                                                      for d, sk in self.aggressors))),
                    "quantisation_ui": self.quant_ui, "log10_ber_min": float(ber[i_min]),
                    "spur_rms_s": self.budget.spur_s, "n_spurs": len(self.spurs_ui),
                    "phase_min_ui": float(phases[i_min]),
                    "training_centre_ui": float(center), "centre_offset_ui": float(center - target_centre),
                    "training_sigma_ui": float(training_sigma),
                    "noise_gain": float(self.noise_gain), "sigma_noise_input_v": float(cfg.rx.noise_rms_v),
                    "eye_width_raw_ui": float(ew_raw), "eye_width_clipped": bool(clipped),
                    "insertion_loss_nyquist_db": self.resp.channel.insertion_loss_db(cfg.f_nyquist),
                    "grid_top_response": float(self.resp.grid_top_response),
                    "xtalk_adjacent_db": (self.resp.channel.xtalk_db(cfg.f_nyquist, 1) if cfg.channel.xtalk == "touchstone"
                                          else cfg.xtalk_db()[0] if cfg.channel.xtalk != "none" else None),
                    "xtalk_source": ("file" if cfg.channel.xtalk == "touchstone" else "model" if cfg.channel.xtalk == "coupled"
                                     else "config" if cfg.channel.xtalk_adjacent_db is not None else "model")
                                    if cfg.channel.xtalk != "none" else None})


def run_statistical(cfg: LinkConfig, resp: LinkResponse | None = None, lane: int = 0,
                    skew_residual_ui: float = 0.0, clock: ForwardedClock | None = None,
                    aggressors: tuple = ()) -> StatResult:
    return StatisticalEngine(cfg, resp, clock, aggressors).run(lane, skew_residual_ui)


__all__ = ["run_statistical", "StatisticalEngine", "StatResult", "IsiModel", "isi_model",
           "tail_probability", "log10_tail", "qfunc", "resolved_targets", "target_keys", "jitter_quadrature"]
