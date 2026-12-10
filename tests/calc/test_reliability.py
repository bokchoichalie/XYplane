import math

import numpy as np
import pytest
from scipy import optimize
from scipy import stats as sps

from xyplane.calc import reliability as rel


def weibull_sample(n, beta, eta, seed):
    return sps.weibull_min.rvs(beta, scale=eta, size=n, random_state=seed)


def censor_at(t, limit):
    return np.minimum(t, limit), t > limit


def test_weibull_mle_recovers_truth():
    t = weibull_sample(5000, 2.0, 100.0, 1)
    f = rel.fit_life(t)
    assert f["params"]["beta"] == pytest.approx(2.0, rel=0.04)
    assert f["params"]["eta"] == pytest.approx(100.0, rel=0.02)
    lo, hi = f["ci"]["beta"]
    assert lo < 2.0 < hi


def test_weibull_mle_matches_scipy():
    t = weibull_sample(300, 1.7, 40.0, 2)
    c, _, scale = sps.weibull_min.fit(t, floc=0)
    f = rel.fit_life(t)
    assert f["params"]["beta"] == pytest.approx(c, rel=1e-3)
    assert f["params"]["eta"] == pytest.approx(scale, rel=1e-3)


def test_weibull_censored_mle_maximises_likelihood():
    t, c = censor_at(weibull_sample(400, 1.5, 50.0, 3), 60.0)
    assert c.any()
    f = rel.fit_life(t, c)
    p = f["params"]
    ll = rel.loglikelihood("weibull", p, t, c)
    assert ll == pytest.approx(f["loglik"])
    for db in (0.97, 1.03):
        for de in (0.97, 1.03):
            q = {"beta": p["beta"] * db, "eta": p["eta"] * de}
            assert rel.loglikelihood("weibull", q, t, c) < ll
    # Dropping the suspensions instead would bias eta low.
    naive = rel.fit_life(t[~c])
    assert naive["params"]["eta"] < p["eta"]
    assert p["eta"] == pytest.approx(50.0, rel=0.1)


def test_exponential_censored_closed_form():
    t = np.array([10.0, 20.0, 30.0, 50.0, 50.0])
    c = np.array([False, False, False, True, True])
    f = rel.fit_life(t, c, dist="exponential")
    assert f["params"]["mean"] == pytest.approx(160.0 / 3)


def test_lognormal_mle_complete_and_censored():
    t = sps.lognorm.rvs(0.5, scale=math.exp(3.0), size=3000, random_state=4)
    f = rel.fit_life(t, dist="lognormal")
    assert f["params"]["mu"] == pytest.approx(np.log(t).mean())
    assert f["params"]["sigma"] == pytest.approx(np.log(t).std())
    tc, c = censor_at(t, np.quantile(t, 0.8))
    g = rel.fit_life(tc, c, dist="lognormal")
    assert g["params"]["mu"] == pytest.approx(3.0, abs=0.05)
    assert g["params"]["sigma"] == pytest.approx(0.5, rel=0.08)
    p = g["params"]
    ll = rel.loglikelihood("lognormal", p, tc, c)
    for q in ({"mu": p["mu"] + 0.02, "sigma": p["sigma"]}, {"mu": p["mu"], "sigma": p["sigma"] * 1.03}):
        assert rel.loglikelihood("lognormal", q, tc, c) < ll


def test_b10_formula():
    f = rel.fit_life(weibull_sample(200, 2.5, 80.0, 5), bp=(0.1, 0.5))
    p = f["params"]
    expect = p["eta"] * (-math.log(0.9)) ** (1 / p["beta"])
    assert f["bp"][0.1]["t"] == pytest.approx(expect)
    assert rel.bp_life("weibull", p, 0.1) == pytest.approx(expect)
    assert f["bp"][0.1]["lo"] < expect < f["bp"][0.1]["hi"]
    assert f["bp"][0.5]["t"] == pytest.approx(p["eta"] * math.log(2) ** (1 / p["beta"]))


def test_rank_regression_close_to_truth():
    t = weibull_sample(2000, 2.0, 100.0, 6)
    for m in ("rrx", "rry"):
        f = rel.fit_life(t, method=m)
        assert f["params"]["beta"] == pytest.approx(2.0, rel=0.06)
        assert f["params"]["eta"] == pytest.approx(100.0, rel=0.03)
        assert f["r2"] > 0.98
    t, c = censor_at(t, 110.0)
    f = rel.fit_life(t, c, method="rry")
    assert f["params"]["eta"] == pytest.approx(100.0, rel=0.08)


def test_rank_regression_exact_line():
    # Points placed exactly on a Weibull line give back its parameters.
    n = 10
    F = (np.arange(1, n + 1) - 0.3) / (n + 0.4)
    t = 30.0 * (-np.log1p(-F)) ** (1 / 3.0)
    for m in ("rrx", "rry"):
        f = rel.fit_life(t, method=m)
        assert f["params"]["beta"] == pytest.approx(3.0)
        assert f["params"]["eta"] == pytest.approx(30.0)


def test_benard_and_johnson_ranks():
    r = rel.rank_positions([3, 1, 2, 4])
    assert r["rank"].tolist() == pytest.approx([1, 2, 3, 4])
    assert r["F"] == pytest.approx((np.arange(1, 5) - 0.3) / 4.4)
    # Textbook Johnson example: t = 1(F) 2(S) 3(F) 4(F) 5(S), n = 5.
    r = rel.rank_positions([1, 2, 3, 4, 5], [False, True, False, False, True])
    inc = (5 + 1 - 1) / (1 + 3)
    assert r["t"].tolist() == [1, 3, 4]
    assert r["rank"] == pytest.approx([1, 1 + inc, 1 + inc + (6 - 1 - inc) / (1 + 2)])


def test_probability_plot_arrays():
    t = weibull_sample(60, 2.0, 100.0, 7)
    pp = rel.probability_plot(t)
    assert len(pp["x"]) == len(pp["y"]) == 60
    assert pp["y"] == pytest.approx(np.log(-np.log(1 - pp["F"])))
    assert np.all(np.diff(pp["line"]["y"]) > 0)
    b = pp["band"]
    assert np.all(b["y_lo"] <= pp["line"]["y"]) and np.all(pp["line"]["y"] <= b["y_hi"])
    assert np.all(b["F_lo"] <= b["F_hi"])
    # The fitted line passes through (ln eta, 0).
    eta = pp["fit"]["params"]["eta"]
    i = np.argmin(abs(pp["line"]["t"] - eta))
    assert abs(pp["line"]["y"][i]) < 0.1
    for d in ("lognormal", "exponential"):
        q = rel.probability_plot(t, dist=d)
        assert np.all(q["band"]["y_lo"] <= q["band"]["y_hi"])
        assert np.all(np.isfinite(q["line"]["y"]))


def test_life_functions():
    p = {"beta": 2.0, "eta": 10.0}
    t = np.array([1.0, 5.0, 10.0])
    f = rel.life_functions("weibull", p, t)
    assert f["R"] == pytest.approx(np.exp(-(t / 10) ** 2))
    assert f["F"] + f["R"] == pytest.approx(1.0)
    assert f["h"] == pytest.approx(2 / 10 * (t / 10))
    assert f["pdf"] == pytest.approx(f["h"] * f["R"])
    e = rel.life_functions("exponential", {"mean": 4.0}, t)
    assert e["h"] == pytest.approx(0.25)


def test_compare_distributions():
    t = weibull_sample(500, 3.0, 100.0, 8)
    res = rel.compare_distributions(t)
    assert res["best"] == "weibull"
    assert [r["aic"] for r in res["results"]] == sorted(r["aic"] for r in res["results"])
    w = res["results"][0]
    assert w["delta_aic"] == 0
    assert w["aic"] == pytest.approx(4 - 2 * w["loglik"])
    assert w["ad"] < min(r["ad"] for r in res["results"][1:])
    # A^2 of a known sample against its own CDF is small.
    assert rel.anderson_darling(t, None, "weibull", {"beta": 3.0, "eta": 100.0}) < 3.0


def test_accelerated_life_arrhenius():
    rng = np.random.default_rng(9)
    ea, a0, beta = 0.7, -9.0, 2.0
    temps = np.repeat([100.0, 125.0, 150.0], 150)
    tk = temps + 273.15
    # a0 + ea/(k T) is ln(eta)
    eta = np.exp(a0 + ea / (rel.BOLTZMANN_EV * tk))
    t = eta * rng.weibull(beta, size=len(temps))
    c = np.zeros(len(t), bool)
    res = rel.accelerated_life(temps, t, c, model="arrhenius", use_stress=40.0)
    assert res["ea_ev"] == pytest.approx(ea, rel=0.05)
    assert res["shape"] == pytest.approx(beta, rel=0.1)
    true_use = math.exp(a0 + ea / (rel.BOLTZMANN_EV * (40 + 273.15)))
    u = res["use"]
    assert u["scale"] == pytest.approx(true_use, rel=0.25)
    assert u["scale_ci"][0] < u["scale"] < u["scale_ci"][1]
    assert u["bp"][0.1]["t"] == pytest.approx(u["scale"] * (-math.log(0.9)) ** (1 / res["shape"]))
    af = rel.acceleration_factor(res, 40.0, 125.0)
    assert af == pytest.approx(math.exp(res["b"] * (1 / 313.15 - 1 / 398.15)))
    assert af > 1


def test_accelerated_life_inverse_power_lognormal_censored():
    rng = np.random.default_rng(10)
    n_pow, K, sigma = 3.0, 1e6, 0.4
    volts = np.repeat([10.0, 15.0, 20.0], 120)
    med = K * volts ** -n_pow
    t = med * np.exp(sigma * rng.standard_normal(len(volts)))
    lim = np.quantile(t, 0.9)
    t, c = censor_at(t, lim)
    res = rel.accelerated_life(volts, t, c, model="inverse_power", dist="lognormal", use_stress=5.0)
    assert res["power_n"] == pytest.approx(n_pow, rel=0.08)
    assert res["shape"] == pytest.approx(sigma, rel=0.12)
    assert res["use"]["scale"] == pytest.approx(K * 5.0 ** -n_pow, rel=0.3)
    with pytest.raises(ValueError):
        rel.accelerated_life(np.full(10, 20.0), np.arange(1.0, 11.0))


def test_basquin_fit():
    rng = np.random.default_rng(11)
    S = np.repeat([300.0, 350.0, 400.0, 500.0, 600.0], 8)
    m, C, sig = 8.0, 10 ** 24.0, 0.15
    logN = math.log10(C) - m * np.log10(S) + sig * rng.standard_normal(len(S))
    N = 10 ** logN
    f = rel.basquin_fit(S, N)
    assert f["m"] == pytest.approx(m, rel=0.05)
    assert f["sigma"] == pytest.approx(sig, rel=0.3)
    assert f["m_ci"][0] < m < f["m_ci"][1]
    assert f["b"] == pytest.approx(-1 / f["m"])
    # S = A N^b reproduces the median life curve.
    n_med = rel.basquin_life(f, 400.0)
    assert f["A"] * n_med ** f["b"] == pytest.approx(400.0)
    assert rel.basquin_strength(f, n_med) == pytest.approx(400.0)
    assert rel.basquin_life(f, 400.0, p=0.1) < n_med


def test_basquin_exact_line_and_runout():
    S = np.array([200.0, 250.0, 300.0, 400.0])
    N = 1e18 * S ** -5.0
    f = rel.basquin_fit(S, N)
    assert f["m"] == pytest.approx(5.0)
    assert f["r2"] == pytest.approx(1.0)
    # Runouts are dropped by "ls" and censored by "mle".
    S2 = np.append(S, [150.0, 150.0])
    N2 = np.append(N, [1e7, 1e7])
    ro = np.array([False] * 4 + [True, True])
    assert rel.basquin_fit(S2, N2, ro)["n_runout"] == 2
    assert rel.basquin_fit(S2, N2, ro)["m"] == pytest.approx(5.0)
    rng = np.random.default_rng(12)
    Sx = np.repeat([200.0, 250.0, 300.0, 400.0, 500.0], 10)
    Nx = 10 ** (18 - 5 * np.log10(Sx) + 0.2 * rng.standard_normal(len(Sx)))
    ro = Nx > 1e7
    Nx = np.minimum(Nx, 1e7)
    g = rel.basquin_fit(Sx, Nx, ro, method="mle")
    assert g["m"] == pytest.approx(5.0, rel=0.1)
    assert g["sigma"] == pytest.approx(0.2, rel=0.3)


def test_fatigue_limit_staircase_hand_calculation():
    # Levels 100..130, d = 10. Failures: 110 x1, 120 x3, 130 x2 (6) vs 6 runouts.
    stress, failed = [], []
    for lvl, nok, nf in ((100, 2, 0), (110, 3, 1), (120, 1, 3), (130, 0, 2)):
        stress += [lvl] * (nok + nf)
        failed += [False] * nok + [True] * nf
    r = rel.fatigue_limit_staircase(stress, failed)
    assert r["event"] == "failure"
    assert r["mean"] == pytest.approx(110 + 10 * (7 / 6 - 0.5))
    q = (6 * 11 - 49) / 36
    assert r["sd_valid"]
    assert r["sd"] == pytest.approx(1.62 * 10 * (q + 0.029))
    with pytest.raises(ValueError):
        rel.fatigue_limit_staircase([100, 110, 125], [True, False, True])


def test_fatigue_limit_staircase_runout_branch():
    # More failures than runouts: runouts analysed, +1/2 sign.
    stress = [100, 110, 110, 120, 120, 120]
    failed = [False, True, False, True, True, True]
    r = rel.fatigue_limit_staircase(stress, failed)
    assert r["event"] == "runout"
    # Runouts at 100 and 110: S0 = 100, F = 2, A = 1.
    assert r["n_events"] == 2
    assert r["mean"] == pytest.approx(100 + 10 * (1 / 2 + 0.5))
    assert not r["sd_valid"]
    assert r["sd"] == pytest.approx(0.53 * 10)


def test_fatigue_limit_logistic():
    rng = np.random.default_rng(13)
    S = rng.uniform(300, 500, 600)
    pf = 1 / (1 + np.exp(-(S - 400) / 15))
    failed = rng.random(600) < pf
    r = rel.fatigue_limit_logistic(S, failed)
    assert r["limit"] == pytest.approx(400, abs=8)
    assert r["limit_ci"][0] < r["limit"] < r["limit_ci"][1]
    assert r["b"] == pytest.approx(1 / 15, rel=0.25)
    with pytest.raises(ValueError):
        rel.fatigue_limit_logistic([1, 2, 3, 4], [False, False, True, True])


def test_degradation_linear():
    rng = np.random.default_rng(14)
    ids, tt, yy = [], [], []
    slopes = rng.lognormal(0.0, 0.3, 30)
    for u, s in enumerate(slopes):
        for ti in (0, 50, 100, 150, 200):
            ids.append(u)
            tt.append(ti)
            yy.append(s * ti * 0.01 + 0.001 * rng.standard_normal())
    res = rel.degradation_fit(ids, tt, yy, threshold=5.0, model="linear", dist="lognormal")
    assert np.allclose(res["t_star"], 5.0 / (slopes * 0.01), rtol=0.05)
    assert not res["censored"].any()
    assert res["life"]["params"]["mu"] == pytest.approx(np.log(500.0), abs=0.2)
    # A unit moving away from the threshold is censored at its last time.
    ids2 = ids + [99] * 3
    tt2 = tt + [0, 100, 200]
    yy2 = yy + [1.0, 0.9, 0.8]
    r2 = rel.degradation_fit(ids2, tt2, yy2, threshold=5.0)
    assert r2["censored"].sum() == 1
    assert r2["t_star"][r2["censored"]][0] == 200


def test_degradation_exponential_exact():
    ids = np.repeat([1, 2, 3, 4], 4)
    tt = np.tile([0.0, 1.0, 2.0, 3.0], 4)
    a = np.repeat([1.0, 1.0, 2.0, 2.0], 4)
    b = np.repeat([0.5, 0.4, 0.5, 0.3], 4)
    yy = a * np.exp(b * tt)
    res = rel.degradation_fit(ids, tt, yy, threshold=20.0, model="exponential")
    assert res["t_star"] == pytest.approx(np.log(20.0 / np.array([1, 1, 2, 2])) / np.array([0.5, 0.4, 0.5, 0.3]))
    assert res["a"] == pytest.approx([1, 1, 2, 2])


def test_crow_amsaa_closed_form():
    t = np.array([5.0, 40.0, 43.0, 175.0, 389.0, 712.0, 747.0, 795.0, 1299.0, 1478.0])
    n, T = len(t), 1500.0
    beta = n / np.sum(np.log(T / t))
    lam = n / T ** beta
    f = rel.crow_amsaa(t, T=T)
    assert f["beta"] == pytest.approx(beta)
    assert f["lam"] == pytest.approx(lam)
    assert f["beta_unbiased"] == pytest.approx(beta * (n - 1) / n)
    assert f["mtbf_inst"] == pytest.approx(1 / (lam * beta * T ** (beta - 1)))
    assert f["mtbf_cum"] == pytest.approx(T / n)
    assert f["beta_ci"][0] < beta < f["beta_ci"][1]

    def ll(b, l_):
        return n * math.log(l_ * b) + (b - 1) * np.sum(np.log(t)) - l_ * T ** b

    for db, dl in ((1.02, 1.0), (0.98, 1.0), (1.0, 1.05), (1.0, 0.95)):
        assert ll(beta * db, lam * dl) < ll(beta, lam)
    c = rel.crow_amsaa_curve(f, [T])
    assert c["N"][0] == pytest.approx(n)
    assert c["mtbf_inst"][0] == pytest.approx(f["mtbf_inst"])
    g = rel.crow_amsaa(t)
    assert g["terminated"] == "failure"
    assert g["beta"] == pytest.approx((n) / np.sum(np.log(t[-1] / t[:-1])))


def test_crow_amsaa_recovers_beta():
    rng = np.random.default_rng(15)
    # NHPP power law: if U ~ Exp(1) arrivals, t_i = (G_i / lam)^(1/beta).
    beta, lam = 0.6, 0.5
    g = np.cumsum(rng.exponential(size=400))
    t = (g / lam) ** (1 / beta)
    f = rel.crow_amsaa(t)
    assert f["beta"] == pytest.approx(beta, rel=0.1)
    assert f["mtbf_inst"] > f["mtbf_cum"]


def test_system_reliability():
    assert rel.series_reliability([0.9, 0.8]) == pytest.approx(0.72)
    assert rel.parallel_reliability([0.9, 0.8]) == pytest.approx(0.98)
    assert rel.k_out_of_n(2, 0.9, n=3) == pytest.approx(3 * 0.9 ** 2 * 0.1 + 0.9 ** 3)
    assert rel.k_out_of_n(1, 0.9, n=3) == pytest.approx(rel.parallel_reliability([0.9] * 3))
    assert rel.k_out_of_n(3, 0.9, n=3) == pytest.approx(rel.series_reliability([0.9] * 3))
    # Unequal components: 2 of 3.
    a, b, c = 0.9, 0.8, 0.7
    expect = a * b * c + a * b * (1 - c) + a * (1 - b) * c + (1 - a) * b * c
    assert rel.k_out_of_n(2, [a, b, c]) == pytest.approx(expect)
    # Time-varying input keeps its shape.
    t = np.array([1.0, 2.0])
    R = np.vstack([np.exp(-t / 10)] * 3)
    out = rel.k_out_of_n(2, R)
    assert out.shape == (2,)
    assert out == pytest.approx([rel.k_out_of_n(2, r, n=3) for r in np.exp(-t / 10)])
    with pytest.raises(ValueError):
        rel.k_out_of_n(4, 0.9, n=3)


def _maximise(nll, start):
    res = optimize.minimize(nll, start, method="Nelder-Mead",
                            options={"xatol": 1e-11, "fatol": 1e-13, "maxiter": 20000})
    return optimize.minimize(nll, res.x, method="BFGS", options={"gtol": 1e-9})


def test_censored_weibull_mle_matches_direct_maximisation():
    # Independent path: the log-likelihood is written here from scipy.stats and maximised numerically.
    t, c = censor_at(weibull_sample(150, 1.8, 70.0, 21), 80.0)
    assert c.any()

    def nll(th):
        beta, eta = math.exp(th[0]), math.exp(th[1])
        return -(sps.weibull_min.logpdf(t[~c], beta, scale=eta).sum()
                 + sps.weibull_min.logsf(t[c], beta, scale=eta).sum())

    res = _maximise(nll, [0.0, math.log(t.mean())])
    f = rel.fit_life(t, c)
    assert f["params"]["beta"] == pytest.approx(math.exp(res.x[0]), rel=1e-4)
    assert f["params"]["eta"] == pytest.approx(math.exp(res.x[1]), rel=1e-4)
    assert f["loglik"] == pytest.approx(-res.fun, abs=1e-6)


def test_censored_lognormal_mle_matches_direct_maximisation():
    t = sps.lognorm.rvs(0.6, scale=math.exp(2.5), size=150, random_state=22)
    t, c = censor_at(t, np.quantile(t, 0.75))

    def nll(th):
        mu, sigma = th[0], math.exp(th[1])
        return -(sps.lognorm.logpdf(t[~c], sigma, scale=math.exp(mu)).sum()
                 + sps.lognorm.logsf(t[c], sigma, scale=math.exp(mu)).sum())

    res = _maximise(nll, [np.log(t).mean(), 0.0])
    f = rel.fit_life(t, c, dist="lognormal")
    assert f["params"]["mu"] == pytest.approx(res.x[0], rel=1e-4)
    assert f["params"]["sigma"] == pytest.approx(math.exp(res.x[1]), rel=1e-4)
    assert f["loglik"] == pytest.approx(-res.fun, abs=1e-6)


def test_complete_mle_matches_scipy_fit():
    t = sps.lognorm.rvs(0.5, scale=20.0, size=200, random_state=23)
    s, _, scale = sps.lognorm.fit(t, floc=0)
    f = rel.fit_life(t, dist="lognormal")
    assert f["params"]["sigma"] == pytest.approx(s, rel=1e-4)
    assert f["params"]["mu"] == pytest.approx(math.log(scale), rel=1e-4)
    e = rel.fit_life(t, dist="exponential")
    assert e["params"]["mean"] == pytest.approx(sps.expon.fit(t, floc=0)[1], rel=1e-9)


def test_life_functions_match_scipy_distributions():
    t = np.array([0.5, 3.0, 12.0, 40.0])
    cases = [("weibull", {"beta": 1.7, "eta": 15.0}, sps.weibull_min(1.7, scale=15.0)),
             ("lognormal", {"mu": 2.0, "sigma": 0.8}, sps.lognorm(0.8, scale=math.exp(2.0))),
             ("exponential", {"mean": 9.0}, sps.expon(scale=9.0))]
    for dist, p, fr in cases:
        f = rel.life_functions(dist, p, t)
        assert f["R"] == pytest.approx(fr.sf(t), rel=1e-12)
        assert f["F"] == pytest.approx(fr.cdf(t), rel=1e-12)
        assert f["pdf"] == pytest.approx(fr.pdf(t), rel=1e-12)
        assert f["h"] == pytest.approx(fr.pdf(t) / fr.sf(t), rel=1e-9)
        assert rel.bp_life(dist, p, 0.1) == pytest.approx(fr.ppf(0.1), rel=1e-12)


@pytest.mark.parametrize("dist", ["weibull", "lognormal"])
def test_accelerated_life_matches_direct_maximisation(dist):
    rng = np.random.default_rng(24)
    temps = np.repeat([100.0, 125.0, 150.0], 50)
    tk = temps + 273.15
    scale = np.exp(-9.0 + 0.7 / (rel.BOLTZMANN_EV * tk))
    if dist == "weibull":
        t = scale * rng.weibull(2.0, size=len(temps))
    else:
        t = scale * np.exp(0.5 * rng.standard_normal(len(temps)))
    t, c = censor_at(t, np.quantile(t, 0.85))
    x = 1.0 / tk
    x0, xs = x.mean(), x.std()
    z = (x - x0) / xs

    def nll(th):
        sc, sh = np.exp(th[0] + th[1] * z), math.exp(th[2])
        if dist == "weibull":
            return -(sps.weibull_min.logpdf(t[~c], sh, scale=sc[~c]).sum()
                     + sps.weibull_min.logsf(t[c], sh, scale=sc[c]).sum())
        u = (np.log(t) - np.log(sc)) / sh
        return -(sps.norm.logpdf(u[~c]).sum() - np.log(t[~c] * sh).sum() + sps.norm.logsf(u[c]).sum())

    res = _maximise(nll, [np.log(t).mean(), 0.0, 0.0])
    f = rel.accelerated_life(temps, t, c, model="arrhenius", dist=dist)
    assert f["b"] == pytest.approx(res.x[1] / xs, rel=1e-3)
    assert f["shape"] == pytest.approx(math.exp(res.x[2]), rel=1e-3)
    assert f["loglik"] == pytest.approx(-res.fun, abs=1e-5)


def test_basquin_ls_matches_polyfit():
    S = np.array([200.0, 220.0, 250.0, 280.0, 300.0, 330.0, 400.0, 450.0])
    N = np.array([4.1e6, 2.0e6, 9.5e5, 2.8e5, 3.3e5, 9.0e4, 4.0e4, 1.1e4])
    f = rel.basquin_fit(S, N)
    slope, icpt = np.polyfit(np.log10(S), np.log10(N), 1)
    resid = np.log10(N) - (icpt + slope * np.log10(S))
    assert f["c1"] == pytest.approx(slope, rel=1e-10)
    assert f["c0"] == pytest.approx(icpt, rel=1e-10)
    assert f["sigma"] == pytest.approx(math.sqrt(resid @ resid / (len(S) - 2)), rel=1e-10)
    lr = sps.linregress(np.log10(S), np.log10(N))
    assert f["r2"] == pytest.approx(lr.rvalue ** 2, rel=1e-10)
    tq = sps.t.ppf(0.975, len(S) - 2)
    assert f["m_ci"] == pytest.approx((-(slope + tq * lr.stderr), -(slope - tq * lr.stderr)), rel=1e-9)


def test_basquin_mle_matches_direct_maximisation():
    rng = np.random.default_rng(25)
    S = np.repeat([200.0, 250.0, 300.0, 400.0, 500.0], 8)
    N = 10 ** (18 - 5 * np.log10(S) + 0.2 * rng.standard_normal(len(S)))
    ro = N > 2e6
    N = np.minimum(N, 2e6)
    assert ro.any()
    x, y = np.log10(S), np.log10(N)

    def nll(th):
        sg = math.exp(th[2])
        r = y - th[0] - th[1] * x
        return -(sps.norm.logpdf(r[~ro], scale=sg).sum()
                 + sps.norm.logsf(y[ro], loc=th[0] + th[1] * x[ro], scale=sg).sum())

    res = _maximise(nll, [18.0, -5.0, math.log(0.2)])
    f = rel.basquin_fit(S, N, ro, method="mle")
    assert f["c0"] == pytest.approx(res.x[0], rel=1e-4)
    assert f["c1"] == pytest.approx(res.x[1], rel=1e-4)
    assert f["sigma"] == pytest.approx(math.exp(res.x[2]), rel=1e-4)


@pytest.mark.parametrize("T", [None, 1500.0])
def test_crow_amsaa_matches_direct_nhpp_maximisation(T):
    t = np.array([5.0, 40.0, 43.0, 175.0, 389.0, 712.0, 747.0, 795.0, 1299.0, 1478.0])
    n, horizon = len(t), (t[-1] if T is None else T)
    slog = np.sum(np.log(t))

    def nll(th):
        b, lam = math.exp(th[0]), math.exp(th[1])
        return -(n * math.log(lam * b) + (b - 1) * slog - lam * horizon ** b)

    res = _maximise(nll, [0.0, math.log(n / horizon)])
    f = rel.crow_amsaa(t, T=T)
    assert f["beta"] == pytest.approx(math.exp(res.x[0]), rel=1e-5)
    assert f["lam"] == pytest.approx(math.exp(res.x[1]), rel=1e-4)


def test_degradation_linear_paths_match_polyfit():
    times = np.array([0.0, 10.0, 20.0, 30.0, 40.0])
    paths = [np.array([0.1, 1.2, 1.9, 3.2, 3.9]), np.array([0.0, 0.7, 1.6, 2.1, 3.0]),
             np.array([0.2, 1.4, 2.0, 3.5, 4.1]), np.array([0.1, 0.9, 1.5, 2.4, 3.3])]
    out = rel.degradation_fit(np.repeat([1, 2, 3, 4], 5), np.tile(times, 4),
                              np.concatenate(paths), threshold=5.0)
    for i, p in enumerate(paths):
        b, a = np.polyfit(times, p, 1)
        assert out["a"][i] == pytest.approx(a)
        assert out["b"][i] == pytest.approx(b)
        assert out["t_star"][i] == pytest.approx((5.0 - a) / b)


def _paths(slopes, start, times):
    ids, tt, yy = [], [], []
    for u, s in enumerate(slopes):
        for ti in times:
            ids.append(u)
            tt.append(ti)
            yy.append(start + s * ti)
    return ids, tt, yy


def test_degradation_decreasing_direction():
    slopes = [-0.5, -0.4, -0.3, -0.6, -0.35]
    ids, tt, yy = _paths(slopes, 10.0, (0.0, 2.0, 4.0, 6.0))
    for direction in ("auto", "decreasing"):
        res = rel.degradation_fit(ids, tt, yy, threshold=4.0, direction=direction)
        assert res["direction"] == "decreasing"
        assert not res["censored"].any()
        assert res["t_star"] == pytest.approx(6.0 / -np.array(slopes))
    # A unit moving away from the threshold is censored at its last time.
    ids2 = ids + [9] * 4
    tt2 = tt + [0.0, 2.0, 4.0, 6.0]
    yy2 = yy + [10.0, 10.5, 11.0, 11.5]
    r2 = rel.degradation_fit(ids2, tt2, yy2, threshold=4.0)
    assert r2["censored"].tolist() == [False] * 5 + [True]
    assert r2["t_star"][-1] == 6.0


def test_degradation_unit_beyond_threshold_fails_at_first_measurement():
    ids, tt, yy = _paths([0.5, 0.4, 0.6, 0.45], 1.0, (1.0, 2.0, 3.0, 4.0))
    ids += [7] * 4
    tt += [1.0, 2.0, 3.0, 4.0]
    yy += [6.0, 6.5, 7.0, 7.5]
    res = rel.degradation_fit(ids, tt, yy, threshold=5.0)
    assert res["direction"] == "increasing"
    i = list(res["ids"]).index(7)
    assert res["t_star"][i] == 1.0
    assert not res["censored"][i]
    # At t = 0 a pseudo failure time of 0 cannot enter a life distribution.
    with pytest.raises(ValueError, match="beyond the threshold"):
        rel.degradation_fit(ids, [0.0 if x == 1.0 else x for x in tt], yy, threshold=5.0)
    with pytest.raises(ValueError):
        rel.degradation_fit(ids, tt, yy, threshold=5.0, direction="sideways")


def test_lognormal_without_spread_has_readable_error():
    with pytest.raises(ValueError, match="times have no spread"):
        rel.fit_life([5.0, 5.0, 5.0], dist="lognormal")
    with pytest.raises(ValueError, match="times have no spread"):
        rel.fit_life([5.0, 5.0, 9.0], [False, False, True], dist="lognormal")


def test_nan_and_bad_unit_inputs_are_rejected():
    S = [100.0, 120.0, 140.0, 160.0]
    with pytest.raises(ValueError, match="finite"):
        rel.basquin_fit([100.0, 120.0, np.nan, 160.0], [1e6, 5e5, 2e5, 1e5])
    with pytest.raises(ValueError, match="finite"):
        rel.basquin_fit(S, [1e6, np.nan, 2e5, 1e5])
    with pytest.raises(ValueError, match="finite"):
        rel.fatigue_limit_staircase([100.0, np.nan, 120.0], [True, False, True])
    with pytest.raises(ValueError, match="finite"):
        rel.fatigue_limit_logistic([100.0, np.nan, 120.0, 130.0], [True, False, True, False])
    with pytest.raises(ValueError, match="finite"):
        rel.degradation_fit([1, 1, 2, 2], [0.0, 1.0, 0.0, np.nan], [1.0, 2.0, 1.0, 2.0], threshold=5.0)
    with pytest.raises(ValueError, match="temp_unit"):
        rel.accelerated_life([100.0, 100.0, 150.0, 150.0], [10.0, 12.0, 5.0, 6.0], temp_unit="F")


def test_logistic_limit_needs_two_stress_levels():
    with pytest.raises(ValueError, match="at least 2 stress levels"):
        rel.fatigue_limit_logistic([100.0] * 4, [True, True, False, False])


def test_input_validation():
    with pytest.raises(ValueError):
        rel.fit_life([1.0, -2.0, 3.0])
    with pytest.raises(ValueError):
        rel.fit_life([1.0, 2.0, 3.0], [True, True, True])
    with pytest.raises(ValueError):
        rel.fit_life([1.0, 2.0], [False])
