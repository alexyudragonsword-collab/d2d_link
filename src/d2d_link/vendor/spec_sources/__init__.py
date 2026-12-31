"""spec_sources, vendored: the shared table of numbers about the outside world.

Pinned at spec_sources@76f321f28335d7fdd09dca5894cb71766891c83d (main, the
merge of PR #84, spec_sources#83: the forwarded clock's Phase-1 / Phase-2
are the phases of two clock wires, and the tutorial's slide 57 table read
by rate; before that bbc0ccb, PR #19, milestone 2: 15 of the 16 UCIe
numbers checked against the consortium's public material, source spec,
issue #2; first pinned at d7b4d1e, PR #1). Copied verbatim under the
two-line header: ``reader.py`` (the reader and its guards),
``data/ucie.yaml`` (the UCIe numbers, keys ``ucie.*``, 20 entries: the 16
this library reads by its old keys, ``ucie.raw_ber_by_rate`` and
``ucie.forwarded_clock_by_rate`` read by their full names, and
``ucie.advanced.spare_lanes_per_32`` and ``ucie.forwarded_clock_phase_ui``,
which only tests read) and ``legacy_keys/d2d_link.yaml``
(this library's old bare keys -> those keys). ``d2d_link.spec`` is the shim
that reads them under the old keys. Only the UCIe table is copied: the
reader loads whatever ``data/*.yaml`` sits next to it. A change to a number
is made upstream and re-pinned here (``tools/vendor_check.py`` checks the
copies against the pin); this ``__init__.py`` is d2d_link's own.
"""

from . import reader

__all__ = ["reader"]
