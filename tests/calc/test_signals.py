import numpy as np

from xyplane.calc import signals as S


def near(a, b, tol=1e-8):
    a, b = np.asarray(a, float), np.asarray(b, float)
    e = float(np.max(np.abs(a - b) / np.maximum(1, np.abs(b)))) if a.shape == b.shape else float("inf")
    assert e <= tol, f"{a} vs {b} (err {e:.3g})"


def test_fft1_basic():
    t = np.arange(16) * 0.1
    y16 = np.sin(2 * np.pi * 2 * t) + 0.5 * np.cos(2 * np.pi * 3.3 * t) + 0.2
    r = S.fft1(y16, 0.1)
    near(r["freq"], [0, 0.625, 1.25, 1.875, 2.5, 3.125, 3.75, 4.375, 5])
    near(r["amp"], [0.22763, 0.069054, 0.132964, 0.904936, 0.287136, 0.465843, 0.196986, 0.11729, 0.052809], 5e-6)
    near(r["phase"], [0, -22.920714, -38.90884, -51.257126, 110.256429, 65.955633, 202.399853, 186.691405, 180], 5e-6)
    near(r["power"], [0.051815, 0.002384, 0.00884, 0.409455, 0.041224, 0.108505, 0.019402, 0.006878, 0.002789], 5e-6)
    near(r["db"][:4], [-12.855419, -23.216272, -17.525312, -0.867643], 5e-6)
    r = S.fft1(y16, 0.1, "hanning", st="twoside", norm="ssa")
    near(r["freq"][[0, 7, 15]], [-4.375, 0, 5])
    near(r["power"][[0, 4, 7]], [0.012808, 3.806314, 0.641208], 5e-6)
    near(r["phase"][[4, 7, 15]], [-303.453243, -720, -1440], 5e-6)
    r = S.fft1(y16, 0.1, norma=True, shift=False)
    near(r["re"][:3], [0.22763, 0.031801, 0.051733], 5e-6)


def test_fft_filters_conv_corr():
    rng = np.random.default_rng(3)
    n = 50
    tt = np.arange(n) * 0.05
    y = np.sin(2 * np.pi * 2 * tt) + 0.6 * np.cos(2 * np.pi * 7.3 * tt) + 0.3 * rng.standard_normal(n) + 1.5
    re, im = rng.standard_normal(n), rng.standard_normal(n)
    resp = np.array([1, 2, 3, 2, 1, 0.5, 0.2])
    y2 = np.roll(y, 3) * 0.5 + 0.1 * rng.standard_normal(n)
    k = [0, 3, 7]
    near(S.fft1(y, 0.05, "hanning", st="twoside", norm="msa")["amp"][k], [0.028662803097, 0.046497128658, 0.056640598775])
    near(S.fft1(y, 0.05, "hanning", st="twoside", norm="msa")["phase"][k], [-110.476127894316, 274.755254158715, -215.549819608281])
    near(S.fft1(y, 0.05, "hamming", st="oneside", norm="tisa")["power"][k], [5.83872836351, 0.000703292167, 0.006700123029])
    near(S.fft1(y, 0.05, "kaiser", beta=3)["amp"][k], [1.518306140462, 0.081948641229, 0.101032163845])
    near(S.ifft1(re, im, 0.05)["re"][k], [-0.148404335046, -0.220842761593, 0.120915615379])
    near(S.fft_filter(tt, y, "low", cutoff=3)[k], [1.767841951937, 2.220871373747, 0.496066426185])
    near(S.fft_filter(tt, y, "bandblock", freq1=1.5, freq2=4, offset=False)[k], [1.059897402224, 0.468377407583, -0.512591954564])
    near(S.fft_filter(tt, y, "threshold", threshold=0.2)[k], [2.712275736416, 2.776973979022, -0.085164690961])
    near(S.fft_filter(tt, y, "lowpp", passf=2, stop=6)[k], [1.883520318708, 2.308395152869, 0.29335017501])
    near(S.corr1(y, y2, 0.05, "linear", True)[1][k], [0.028737511654, 0.097956777901, 0.141866379875])
    near(S.corr1(y, y2, 0.05, "circular", True)[1][k], [0.774666005478, 0.695490500489, 0.867247715239])
    near(S.conv(y, resp, 0.05, norm=True)[1][k], [0.617543741946, 3.637717357983, 2.97044908345])
    near(S.conv(y, resp, 0.05, norm=True, wrap=True, circular=True)[1][k], [3.811875345223, 4.645333277971, 1.629261592288])
    near(S.deconv(S.conv(y, resp, 0.05)[1], resp, 0.05)[1][k], [11.912418782138, 12.196575938448, -0.374046580352], 1e-7)
