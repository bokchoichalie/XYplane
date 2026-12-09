import numpy as np

from xyplane.calc import peaks as PK


def near(a, b, tol=1e-8):
    a, b = np.asarray(a, float), np.asarray(b, float)
    e = float(np.max(np.abs(a - b) / np.maximum(1, np.abs(b)))) if a.shape == b.shape else float("inf")
    assert e <= tol, f"{a} vs {b} (err {e:.3g})"


i = np.arange(401.0)
g = lambda c, w, h: h * np.exp(-0.5 * ((i - c) / w) ** 2)  # noqa: E731
P5 = g(50, 5, 10) + g(120, 5, 1) + g(200, 5, 3) + g(260, 5, 5) + g(330, 5, 0.3)
c1 = lambda r: [v + 1 for v in r["center"]]  # noqa: E731


def test_pkfind_filters():
    assert c1(PK.find_peaks(i, P5, filt="none")) == [51, 121, 201, 261, 331]
    assert c1(PK.find_peaks(i, P5, filt="hp", value=20)) == [51, 201, 261]
    assert c1(PK.find_peaks(i, P5 + 10, filt="h", value=12)) == [51, 201, 261]
    assert c1(PK.find_peaks(i, P5 - 3, filt="num", value=3)) == [51, 161, 373]
    assert c1(PK.find_peaks(i, P5 - 3, direction="p", filt="none")) == [51, 261]


def test_pkfind_npts_window():
    sp = np.arange(1.0, 1001)
    yy = np.zeros(1000)
    for m, d in enumerate(range(1, 16)):
        yy[30 + 60 * m], yy[30 + 60 * m + d] = 5, 4
    pa = c1(PK.find_peaks(sp, yy, direction="p", filt="none", npts=4))
    assert [d for m, d in enumerate(range(1, 16)) if 31 + 60 * m + d in pa] == list(range(5, 16))


def test_pkfind_window_method():
    assert c1(PK.find_peaks(i, P5, method="win", option="r", height=0.5, width=10, filt="none")) == [51, 201, 261]
    assert c1(PK.find_peaks(i, P5 + 10, method="win", option="p", height=20, width=10, filt="none")) == [51, 261]
    e1 = g(330, 15, 6) + g(392, 2, 4) + 0.5
    assert c1(PK.find_peaks(i, e1, method="win", option="r", height=1, width=100, filt="none")) == [331, 393]
    assert c1(PK.find_peaks(i, P5, method="win", option="p", height=20, width=50, filt="none")) == [51, 261]


def test_baseline_find_integrate_fit():
    xp = np.linspace(0, 100, 401)
    gg = lambda xc, w, hh: hh * np.exp(-0.5 * ((xp - xc) / w) ** 2)  # noqa: E731
    yp = 2 + 0.01 * xp + gg(20, 2, 10) + gg(62, 4, 8)
    b = PK.baseline(xp, yp, "user", anchors=PK.anchor_points(xp, yp, 8, "d2"))
    assert float(np.max(np.abs(b - (2 + 0.01 * xp)))) < 0.05
    fp = PK.find_peaks(xp, yp - b, "max", "p", 2, 0, "hp", 20)
    assert [round(xp[c]) for c in fp["center"]] == [20, 62]
    ig = PK.integrate_peaks(xp, yp - b, fp["center"])
    near([q["area"] for q in ig], [10 * 2 * np.sqrt(2 * np.pi), 8 * 4 * np.sqrt(2 * np.pi)], 2e-3)
    near([q["fwhm"] for q in ig], [2 * 2.35482, 4 * 2.35482], 2e-3)
    mp = PK.multi_peak_fit(xp, yp - 0.01 * xp, [20, 62], "Gauss")
    near([q["center"] for q in mp["peaks"]], [20, 62], 1e-6)
    near([q["area"] for q in mp["peaks"]], [10 * 2 * np.sqrt(2 * np.pi), 8 * 4 * np.sqrt(2 * np.pi)], 1e-6)
    mv = PK.multi_peak_fit(xp, yp - 0.01 * xp, [20, 62], "Voigt")
    near([q["center"] for q in mv["peaks"]], [20, 62], 1e-4)
