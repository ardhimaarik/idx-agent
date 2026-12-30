"""Monte Carlo of the DCA plan (no network)."""

import numpy as np
import pytest

from idx_agent import simulate


def test_zero_volatility_equals_compounding():
    r = 0.01
    out = simulate.simulate(1_000.0, 100.0, 2, np.array([r]), div_yield=0.0, inflation=0.0, sims=50, seed=1)
    nav = 1_000.0
    for _ in range(24):
        nav = (nav + 100.0) * (1 + r)
    assert out["p10"][-1] == pytest.approx(nav) == pytest.approx(out["p90"][-1])
    assert out["contributed"] == [1_000.0, 2_200.0, 3_400.0]


def test_percentiles_are_ordered_and_inflation_deflates():
    rets = np.random.default_rng(0).normal(0.008, 0.06, 240)
    out = simulate.simulate(0.0, 15_000_000, 10, rets, sims=500, seed=2)
    assert all(a <= b <= c for a, b, c in zip(out["p10"], out["p50"], out["p90"]))
    assert out["real_p50"][-1] == pytest.approx(out["p50"][-1] / 1.03 ** 10)
    assert 0.0 <= out["prob_below_contributed"] <= 1.0
