import numpy as np
import pytest

from xyplane.calc import analysis as A

N = np.nan


def close(got, want, tol=1e-9):
    g, w = np.asarray(got, float), np.asarray(want, float)
    same = g.shape == w.shape and np.array_equal(np.isnan(g), np.isnan(w)) and np.nanmax(np.abs(g - w), initial=0) <= tol
    assert same, f"\n got {np.round(g, 6)}\nwant {np.round(w, 6)}"


X0 = [0, 1, 2.5, 3, 4.2, 5, 6.1, 7]
Y0 = [0.3, 1.1, 0.4, 2.0, 1.5, 3.3, 2.2, 0.9]
XI = [-1, 0.5, 2, 3.7, 6.5, 7.5, 9]
INTERP = {("linear", "extrap"): [-0.5, 0.7, 0.6333333333333333, 1.7083333333333333, 1.622222222222222, 0.17777777777777792, -1.9888888888888885],
          ("linear", "miss"): [N, 0.7, 0.6333333333333333, 1.7083333333333333, 1.622222222222222, N, N],
          ("linear", "repeat"): [0.3, 0.7, 0.6333333333333333, 1.7083333333333333, 1.622222222222222, 0.9, 0.9],
          ("spline", "extrap"): [-9.048068597988541, 1.3648620427134674, -0.18972408542693442, 1.7885293168694598, 1.3532651761028964, 1.850397583844213, 20.95860415915376],
          ("akima", "extrap"): [-1.513333333333333, 0.8266666666666667, 0.5064264947541399, 1.6544313859081357, 1.6666666666666665, 0.022222222222222587, -3.2777777777777803],
          ("akima", "repeat"): [0.3, 0.8266666666666667, 0.5064264947541399, 1.6544313859081357, 1.6666666666666665, 0.9, 0.9]}


@pytest.mark.parametrize("method,option", list(INTERP))
def test_interp1(method, option):
    close(A.interp1(X0, Y0, XI, method, option), INTERP[(method, option)])


def test_interp1_natural_and_bspline():
    close(A.interp1(X0, Y0, XI, "spline", boundary="natural"),
          [-0.5000000000000001, 0.9514155536558686, -0.07833941317377802, 1.7892100611148998, 1.5519987217043014, 0.24800127829569868, -3.5889815078329343])
    close(A.interp1(X0, Y0, XI, "bspline", sf=0.5),
          [-0.5, 1.025309743050499, 0.5106592816181597, 1.6415407176366872, 1.5490948388417265, 0.1777777777777776, -1.988888888888889])


def test_akima_five_points():
    a5 = A._akima_interp1(np.array([0, 1, 3, 4, 6.]), np.array([1, 3, 2, 5, 4.]))
    close(a5([-1.0]), [-8 / 3])


def test_polygon_area():
    assert abs(A.polygon_area([0, 4, 4, 1, 0], [0, 0, 3, 4, 2]) - 13.5) < 1e-12
    assert abs(A.polygon_area([0, 1, 4, 4, 0], [2, 4, 3, 0, 0]) + 13.5) < 1e-12


def test_trace_interp():
    t = np.linspace(0, 1.6 * np.pi, 7)
    tx, ty = np.cos(t) * (1 + 0.1 * t), np.sin(t)
    rx, ry = A.trace_interp([tx, ty], "linear")
    assert len(rx) == 35
    close(rx[:6], [1, 0.943199, 0.886398, 0.829597, 0.772796, 0.699777], 5e-7)
    rx, ry = A.trace_interp([tx, ty], "spline", 10)
    close(np.r_[rx, ry], [1, 0.822218, 0.343813, -0.309428, -0.876264, -1.258912, -1.236317, -0.766435, -0.163962, 0.464346,
                          0, 0.611684, 0.951944, 0.971122, 0.714657, 0.19605, -0.401424, -0.838437, -0.986216, -0.951057], 5e-7)
    o = A.trace_interp([[0, 1, 3, 2, 5], [1, 0, 2, 4, 3], [0, 2, 1, 5, 3]], "spline", 4)
    close(np.r_[tuple(o)], [0, 2.60818, 2.038526, 5, 1, 1.258219, 3.927756, 3, 0, 1.170388, 4.427206, 3], 5e-7)
    assert len(A.trace_interp([[0, 1, 3, 2, 5], [1, 0, 2, 4, 3], [0, 2, 1, 5, 3]])[0]) == 25


X1, Y1, X2, Y2 = [0, 1, 2, 3, 4, 5], [1, 3, 2, 5, 4, 6], [0.5, 1.5, 2.5, 3.5, 6], [2, 1, 4, 3, 5]


def test_curve_math():
    close(A.curve_math(X1, Y1, "sub", X2, Y2)[1], [-1.5, 1.5, -0.5, 1.5, 0.6, 1.8])
    gx, gy = A.curve_math(X1, Y1, "sub", X2, Y2, common=True)
    close(gx, [0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5])
    close(gy, [0, 1.5, 1.5, -0.5, -0.5, 1.5, 1.5, 0.6, 1.8])
    close(A.curve_math(X1, Y1, "div", X2, Y2)[1], [0.4, 2, 0.8, 1.428571428571, 1.176470588235, 1.428571428571], 1e-9)
    close(A.curve_math(X1, Y1, "custom", X2, Y2, formula="y1*2+y2")[1], [4.5, 7.5, 6.5, 13.5, 11.4, 16.2])
    close(A.curve_math(X1, Y1, "pow", const=2)[1], [1, 9, 4, 25, 16, 36])
    close(A.subtract_line(X1, Y1, 0.5, 1, 4, 3)[1], [0.285714285714, 1.714285714286, 0.142857142857, 2.571428571429, 1, 2.428571428571], 1e-9)
    close(A.column_math(Y1, "sub", Y2), [-1, 2, -2, 2, -1, N])
    with pytest.raises(A.AnalysisError):
        A.curve_math(X1, Y1, "custom", X2, Y2, formula="__import__('os')")


def test_normalize_curve():
    for m, w in (("snd", [-1.336306, -0.267261, -0.801784, 0.801784, 0.267261, 1.336306]), ("norm", [0.104828, 0.314485, 0.209657, 0.524142, 0.419314, 0.628971]),
                 ("median", [0.285714, 0.857143, 0.571429, 1.428571, 1.142857, 1.714286]), ("range100", [0, 40, 20, 80, 60, 100])):
        close(A.normalize_curve(Y1, m), w, 5e-7)
    close(A.normalize_curve(Y1, "mode"), [N] * 6)
    close(A.normalize_curve(Y1, "ref", ref=Y2, to="mean"), [0.857143, 2.571429, 1.714286, 4.285714, 3.428571, 5.142857], 5e-7)


def test_reduce():
    rng = np.random.default_rng(7)
    xr = np.sort(rng.uniform(0, 10, 37))
    yr = rng.normal(0, 1, 37)
    close(np.array(A.reduce_by_group(xr, yr, "points", points=8)), [[1.081514, 3.029786, 5.163258, 7.193973, 9.344791],
                                                                     [-0.102263, 0.214042, 0.313616, -0.006451, -0.785371]], 5e-7)
    close(np.array(A.reduce_by_group(xr, yr, "groups", groups=5, xstats="first", ystats="min")),
          [[0.052653, 2.153087, 4.450763, 6.125396, 8.212284], [-1.225056, -1.547145, -1.199289, -1.187195, -1.99242]], 5e-7)
    close(np.array(A.reduce_by_group(xr, yr, "inc", "bin", xincr=1.5, start=0.5, xstats="center", ystats="sd")),
          [[1.25, 2.75, 4.25, 5.75, 7.25, 8.75, 10.25], [0.033009, 1.241396, 0.773461, 0.682041, 0.877174, 1.167137, 1.081343]], 5e-7)
    close(A.reduce_by_group(xr, yr)[0], [1.337933, 3.886669, 6.331924, 8.986705], 5e-7)
    assert len(A.reduce_by_group(xr, yr, "groups")[0]) == 3
    xe = np.round(np.arange(100) * 0.1, 10)
    ye = np.sin(xe)
    gx, gy = A.reduce_even(xe, ye, "inter", dx=0.25, method="yfirstxfirst")
    assert len(gx) == 40 and abs(gy[1] - np.sin(0.3)) < 1e-12
    gx, gy = A.reduce_even(xe, ye, "bins", bins=10)
    assert abs(gx[0] - 0.495) < 1e-12 and abs(gy[-1] - np.mean(ye[90:99])) < 1e-12
    gx, _ = A.reduce_even(xe, ye, "ratio", rfactor=3)
    assert abs(gx[-1] - 10.0) < 1e-9 and abs(gx[0] - 0.1) < 1e-12
    with pytest.raises(A.AnalysisError):
        A.reduce_even(xr, yr, "ratio")
    # Every N points inside an X range: X 2.0 to 3.9 is 20 points, so N = 5 gives 4, starting at 2.0.
    gx, gy = A.reduce_even(xe, ye, "ratio", rfactor=5, start=2.0, end=3.95, method="yfirstxfirst")
    close(gx, [2.0, 2.5, 3.0, 3.5])
    close(gy, np.sin([2.0, 2.5, 3.0, 3.5]))
    with pytest.raises(A.AnalysisError, match="in the X range"):
        A.reduce_even(xe, ye, "ratio", start=2.0, end=2.05)
    # A point chosen from a group keeps its own X, so it lies on the data.
    gx, gy = A.reduce_even(xe, ye, "bins", bins=10, method="yfirstxfirst")
    close(gx, xe[::10])
    close(gy, ye[::10])
    gx, gy = A.reduce_even(xr, yr, "bins", bins=3, method="yranxbinc", seed=4)
    assert all(np.any((xr == a) & (yr == b)) for a, b in zip(gx, gy))
    gx, gy = A.reduce_even(xe, ye, "ratio", rfactor=4, method="yranxbinc", seed=4)
    assert all(np.any((xe == a) & (ye == b)) for a, b in zip(gx, gy))
    rx, ry, cx, cn = A.reduce_dup_x([3, 1, 1, 2, 2, 2, 4, 4, 5, 1.0000000001], [7, 1, 2, 3, 4, 8, 5, 9, 6, 4], "sd")
    close(np.r_[rx, ry], [1, 2, 3, 4, 5, 1.527525, 2.645751, 7, 2.828427, 6], 5e-7)
    close(np.r_[cx, cn], [1, 2, 4, 3, 3, 2])


def test_merge_curves():
    curves = [{"x": [0, 2, 1, 3], "y": [1, 2, 3, 4]}, {"x": [0.5, 5, 1.5], "y": [9, 8, 7]}]
    close(np.r_[A.merge_curves(curves)], [0, 0.5, 1, 1.5, 2, 3, 5, 1, 9, 3, 7, 2, 4, 8])
    close(A.merge_curves(curves, "desc")[1], [8, 4, 2, 7, 3, 9, 1])


def test_interp2_and_interp3():
    rng = np.random.default_rng(7)
    rng.uniform(0, 10, 37)
    rng.normal(0, 1, 37)
    xs, ys = rng.uniform(0, 4, 30), rng.uniform(0, 4, 30)
    zs = np.sin(xs) * np.cos(ys) + 0.1 * xs
    q = ([0.5, 1.2, 2.0], [0.5, 2.2, 2.0])
    d2 = (xs - 0.5) ** 2 + (ys - 0.5) ** 2
    w = 1 / (3 * d2[d2 <= 4] + 1)
    close(A.interp2(xs, ys, zs, *q, "wa")[0], np.sum(w * zs[d2 <= 4]) / np.sum(w))
    close(A.interp2(xs, ys, zs, [xs[3] + 1e-6], [ys[3]], "nr"), [zs[3]])
    r = A.interp2(xs, ys, zs, [-5.0], [-5.0], "ta")
    assert np.isnan(r[0])
    x3, y3, z3 = rng.uniform(0, 1, 40), rng.uniform(0, 1, 40), rng.uniform(0, 1, 40)
    gx, gy, gz, gf = A.interp3(x3, y3, z3, x3 ** 2 + y3 - z3, 3)
    assert len(gx) == 27 and gx[0] == gx[8] and gz[0] != gz[1]
    close(gf, gx ** 2 + gy - gz, 1e-9)
    gx, gy, gz = A.grid_interp2d(np.repeat([0, 1, 2.], 3), np.tile([0, 1, 2.], 3), np.repeat([0, 1, 2.], 3) + np.tile([0, 10, 20.], 3), 5, 3)
    close(gz[:5], [0, 0.5, 1, 1.5, 2])


def test_interp2_kriging_and_spline():
    r2 = np.random.default_rng(2)
    kx, ky = r2.uniform(0, 1, 40), r2.uniform(0, 1, 40)
    kz = np.sin(3 * kx) + ky
    tx, ty = [0.2, 0.5, 0.7], [0.3, 0.5, 0.9]
    close(A.interp2(kx, ky, kz, tx, ty, "rk", smooth=1.5), [0.8454060197050879, 1.4942882269157693, 1.7609739424027802], 1e-10)
    close(A.interp2(kx, ky, kz, tx, ty, "sp", smooth=0.5), [0.8720703380760049, 1.487272822420068, 1.7642150366814149], 1e-10)
    with pytest.raises(A.AnalysisError):
        A.interp2(kx, ky, kz, tx, ty, "sp", smooth=0)


def test_keep_points_takes_original_points_evenly_over_the_rows():
    x = np.r_[0, 0.5, 1, 1, 2, 30, 80, 120, 300, 600.0]
    y = np.r_[0, 8, 15, 22, 25, 25, 27, 28, 34, 44.0]
    gx, gy = A.reduce_even(x, y, "keep", keep=4)
    close(gx, [0, 1, 80, 600])
    close(gy, [0, 22, 27, 44])
    # 100 rows to 50: first and last kept, the rest evenly between, each an original point.
    xe = np.arange(100.0)
    gx, gy = A.reduce_even(xe, xe ** 2, "keep", keep=50)
    assert len(gx) == 50 and gx[0] == 0 and gx[-1] == 99
    assert all(np.any((xe == a) & (xe ** 2 == b)) for a, b in zip(gx, gy))
    # Rows stay in their order, even when X turns back.
    gx, _ = A.reduce_even([0, 5, 10, 5, 0], [1, 2, 3, 4, 5], "keep", keep=3)
    close(gx, [0, 10, 0])
    # Asking for more points than there are keeps them all; an X range keeps only its rows.
    assert len(A.reduce_even(x, y, "keep", keep=500)[0]) == 10
    close(A.reduce_even(x, y, "keep", keep=2, start=10, end=500)[0], [30, 300])
