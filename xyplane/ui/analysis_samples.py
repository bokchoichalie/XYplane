"""Made-up data for the pictures of the analysis picker: for each analysis, data like a real measurement it is
used on, the inputs and settings to run it with, and the result columns that say the most.

build(op)   A Sample for `op`, or None for an analysis that makes a new table instead of reading one.
make_params(op)   For such an analysis, the example settings to make its design with.

The data is fixed (seeded), so a picture is the same every time and tests can check it.
"""

from dataclasses import dataclass, field

import numpy as np

from xyplane.calc import doe
from xyplane.model import Book, Column, Folder, Project, Sheet
from xyplane.ui import doe_ops
from xyplane.ui.analysis_core import default_inputs


@dataclass
class Sample:
    """One analysis set up on made-up data.

    project   The project holding `book`; run_op adds its result books here.
    book      The book of the data. Its meta holds a design ("doe") for the DOE analyses.
    sheet     The sheet of the data.
    chosen    The inputs: input key to a Column of `sheet`, or a list of Columns.
    params    Settings that differ from the analysis defaults, passed to op.resolve.
    show      Result table columns to draw, by name, in order. Empty: the first columns.
    story     One short line on what the data is, such as "Tensile test of a steel bar".
    """

    project: Project
    book: Book
    sheet: Sheet
    chosen: dict
    params: dict = field(default_factory=dict)
    show: tuple = ()
    story: str = ""


class _Source:
    """The Source shape default_inputs reads: a book, a sheet and its columns, no graph."""

    def __init__(self, book, sheet):
        self.book, self.sheet, self.columns, self.graph, self.x = book, sheet, list(sheet.columns), None, None


@dataclass
class _Spec:
    """What a builder returns. `pick` names the columns of inputs default_inputs would not choose rightly:
    input key to a column name or a list of names."""

    cols: list
    story: str
    pick: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    show: tuple = ()
    meta: dict = field(default_factory=dict)
    sheet: str = "Sample"


def _rng():
    return np.random.default_rng(7)


def _c(name, values, role="Y", unit=""):
    return Column(name, values, role=role, unit=unit)


def _gauss(x, center, height, fwhm):
    return height * np.exp(-4 * np.log(2) * ((x - center) / fwhm) ** 2)


# Fitting

def _fit_linear():
    rng = _rng()
    x = np.linspace(0, 10, 25)
    y = 3.4 + 2.1 * x + rng.normal(0, 0.6, x.size)
    return _Spec([_c("Concentration", x, "X", "mg/L"), _c("Signal", y, unit="mV")],
                 "Calibration line of a sensor", show=("Parameter", "Value", "Standard Error"))


def _fit_poly():
    rng = _rng()
    t = np.linspace(0, 100, 30)
    y = 0.5 + 0.12 * t + 0.0018 * t ** 2 + rng.normal(0, 0.15, t.size)
    return _Spec([_c("Temperature", t, "X", "C"), _c("Output", y, unit="mV")],
                 "Slightly curved response of a thermocouple", show=("Parameter", "Value", "Standard Error"))


def _fit_nl():
    rng = _rng()
    t = np.linspace(0, 200, 50)
    y = 25 + 60 * np.exp(-t / 40) + rng.normal(0, 0.8, t.size)
    return _Spec([_c("Time", t, "X", "s"), _c("Temperature", y, unit="C")],
                 "Cooling of a hot sample in air", show=("Parameter", "Value", "Standard Error"))


def _fit_user():
    rng = _rng()
    t = np.linspace(0, 20, 60)
    y = 800 * np.exp(-t / 4) + 50 + rng.normal(0, 12, t.size)
    return _Spec([_c("Time", t, "X", "ns"), _c("Intensity", y, unit="counts")], "Fluorescence decay of a dye",
                 params={"name": "Decay", "expr": "a*exp(-x/t) + c", "params": "a, t, c", "init": "500, 3, 10"},
                 show=("Parameter", "Value", "Standard Error"))


def _fit_multi():
    rng = _rng()
    temp, press = rng.uniform(150, 200, 30), rng.uniform(1, 5, 30)
    y = 20 + 0.35 * (temp - 150) - 2.5 * press + rng.normal(0, 1.0, 30)
    return _Spec([_c("Yield", y, unit="%"), _c("Temperature", temp, unit="C"), _c("Pressure", press, unit="bar")],
                 "Reaction yield against temperature and pressure", show=("Parameter", "Value", "Prob>|t|"))


def _fit_global():
    rng = _rng()
    t = np.linspace(0, 15, 40)
    a = 5 * np.exp(-t / 3) + 0.5 + rng.normal(0, 0.06, t.size)
    b = 3 * np.exp(-t / 3) + 0.3 + rng.normal(0, 0.06, t.size)
    return _Spec([_c("Time", t, "X", "s"), _c("Sample 1", a, unit="V"), _c("Sample 2", b, unit="V")],
                 "Two decays that share one time constant", params={"shared": "t1"},
                 show=("Dataset", "Parameter", "Value", "Shared"))


def _simulate():
    return _Spec([], "A curve made from parameter values",
                 params={"model": "Gauss", "values": "0.2, 5, 1.5, 4", "xmin": 0, "xmax": 10, "noise": 1},
                 show=())


# Signal

def _smooth():
    rng = _rng()
    t = np.linspace(0, 10, 200)
    y = 2 * np.sin(2 * np.pi * t / 5) + rng.normal(0, 0.35, t.size)
    return _Spec([_c("Time", t, "X", "s"), _c("Signal", y, unit="V")], "Noisy signal of a slow oscillation",
                 params={"npts": 15})


def _fft():
    rng = _rng()
    n = 256
    t = np.arange(n) / n
    y = np.sin(2 * np.pi * 16 * t) + 0.5 * np.sin(2 * np.pi * 40 * t) + rng.normal(0, 0.1, n)
    return _Spec([_c("Time", t, "X", "s"), _c("Acceleration", y, unit="g")], "Vibration with two tones",
                 show=("Frequency", "Amplitude"))


def _ifft():
    n = 128
    t = np.arange(n) / n
    y = np.exp(-6 * t) * np.cos(2 * np.pi * 10 * t)
    spec = np.fft.fftshift(np.fft.fft(y))
    return _Spec([_c("Real", spec.real), _c("Imaginary", spec.imag)], "Spectrum of a decaying oscillation",
                 pick={"re": "Real", "im": "Imaginary"}, show=("Time", "Real", "Amplitude"))


def _fft_filter():
    rng = _rng()
    t = np.linspace(0, 1, 256, endpoint=False)
    y = np.sin(2 * np.pi * 3 * t) + 0.4 * np.sin(2 * np.pi * 50 * t) + rng.normal(0, 0.05, t.size)
    return _Spec([_c("Time", t, "X", "s"), _c("Signal", y, unit="V")], "Slow signal with 50 Hz mains pickup",
                 params={"kind": "low", "cutoff": 15})


def _pulses(n):
    x = np.zeros(n)
    for at, h in ((15, 1.0), (45, 0.6), (70, 0.9)):
        x[at:at + 8] = h
    return x


def _conv():
    resp = np.exp(-np.arange(20) / 5.0)
    return _Spec([_c("Signal", _pulses(100), unit="V"), _c("Response", resp)],
                 "Square pulses blurred by a detector response", pick={"sig": "Signal", "resp": "Response"},
                 params={"norm": True})


def _deconv():
    rng = _rng()
    resp = np.exp(-np.arange(20) / 5.0)
    blurred = np.convolve(_pulses(100), resp / resp.sum())[:100] + rng.normal(0, 0.0005, 100)
    return _Spec([_c("Signal", blurred, unit="V"), _c("Response", resp)],
                 "Pulses blurred by a known detector response", pick={"sig": "Signal", "resp": "Response"})


def _signal_corr():
    rng = _rng()
    base = np.convolve(rng.normal(0, 1, 160), np.ones(6) / 6, mode="same")
    a = base[10:150]
    b = base[5:145] + rng.normal(0, 0.03, 140)
    return _Spec([_c("Sensor 1", a, unit="V"), _c("Sensor 2", b, unit="V")], "Two sensors on a pipe, one 5 samples behind",
                 params={"norm": True}, show=("Lag", "Correlation"))


def _signal_interp():
    t = np.linspace(0, 10, 12)
    y = 20 + 4 * np.sin(t / 1.8) + 0.5 * t
    return _Spec([_c("Time", t, "X", "h"), _c("Temperature", y, unit="C")], "Twelve readings of a slow drift",
                 params={"method": "spline", "npts": 100})


def _baseline():
    rng = _rng()
    x = np.linspace(400, 700, 200)
    y = 0.3 + 0.004 * (x - 400) + _gauss(x, 480, 2.0, 25) + _gauss(x, 600, 1.4, 30) + rng.normal(0, 0.02, x.size)
    return _Spec([_c("Wavenumber", x, "X", "cm-1"), _c("Intensity", y, unit="counts")],
                 "Two bands on a rising background", params={"anchor_method": "even", "anchors": 6})


def _envelope():
    t = np.linspace(0, 10, 500)
    y = np.exp(-t / 3) * np.sin(2 * np.pi * 3 * t)
    return _Spec([_c("Time", t, "X", "s"), _c("Displacement", y, unit="mm")], "Ringing of a struck plate")


# Calculus

def _integrate():
    rng = _rng()
    t = np.linspace(0, 10, 200)
    y = 0.02 + _gauss(t, 3, 40, 0.8) + _gauss(t, 6.5, 25, 1.0) + rng.normal(0, 0.4, t.size)
    return _Spec([_c("Time", t, "X", "min"), _c("Signal", y, unit="mAU")], "Chromatogram with two peaks",
                 params={"baseline": True}, show=("Item", "Value"))


def _diff():
    rng = _rng()
    t = np.linspace(0, 10, 200)
    y = 5 * np.sin(2 * np.pi * t / 8) + rng.normal(0, 0.01, t.size)
    return _Spec([_c("Time", t, "X", "s"), _c("Position", y, unit="mm")], "Position of a part on a slide",
                 params={"smooth": True, "npts": 11})


def _polygon():
    a = np.linspace(0, 2 * np.pi, 60, endpoint=False)
    r = 10 * (1 + 0.15 * np.cos(3 * a))
    x, y = r * np.cos(a), 0.8 * r * np.sin(a)
    return _Spec([_c("X", x, "X", "mm"), _c("Y", y, unit="mm")], "Outline of a cross-section",
                 show=("Item", "Value"))


# Peaks

def _spectrum(show):
    rng = _rng()
    x = np.linspace(400, 700, 161)
    y = 0.05 + _gauss(x, 450, 3.0, 24) + _gauss(x, 530, 5.0, 30) + _gauss(x, 620, 2.0, 26)
    y = y + rng.normal(0, 0.03, x.size)
    return _Spec([_c("Wavelength", x, "X", "nm"), _c("Absorbance", y)], "Absorbance spectrum with three bands",
                 show=show)


# Curves

def _runs(n=3):
    rng = _rng()
    t = np.linspace(0, 20, 60)
    cols = [_c("Time", t, "X", "s")]
    cols += [_c(f"Run {i + 1}", 10 * (1 - np.exp(-t / 6)) + rng.normal(0, 0.25, t.size), unit="N") for i in range(n)]
    return cols


def _average():
    return _Spec(_runs(), "Three repeats of a step response")


def _merge():
    x = np.linspace(0, 10, 101)
    base = 5 + 3 * np.sin(x / 1.6)
    parts = [(x <= 4, 0.0), ((x > 4) & (x <= 7), 0.12), (x > 7, -0.1)]
    cols = [_c("Position", x, "X", "mm")]
    cols += [_c(f"Scan {i + 1}", np.where(m, base + off, np.nan), unit="mV") for i, (m, off) in enumerate(parts)]
    return _Spec(cols, "Three scans of neighboring ranges joined into one curve")


def _curve_math():
    rng = _rng()
    x = np.linspace(400, 700, 100)
    blank = 0.08 + 0.0002 * (x - 400) + rng.normal(0, 0.003, x.size)
    sample = blank + _gauss(x, 520, 0.9, 50) + rng.normal(0, 0.005, x.size)
    return _Spec([_c("Wavelength", x, "X", "nm"), _c("Sample", sample), _c("Blank", blank)],
                 "Sample spectrum minus the blank spectrum",
                 pick={"x": "Wavelength", "y": "Sample", "rx": "Wavelength", "ry": "Blank"}, params={"op": "sub"})


def _column_math():
    rng = _rng()
    ref = 1000 - 0.8 * (np.linspace(0, 300, 60) - 150) ** 2 / 100 + rng.normal(0, 4, 60)
    sample = ref * (0.8 - 0.3 * np.exp(-((np.linspace(0, 300, 60) - 150) / 30) ** 2))
    return _Spec([_c("Sample", sample, unit="counts"), _c("Reference", ref, unit="counts")],
                 "Sample light divided by the lamp reference", pick={"a": "Sample", "b": "Reference"},
                 params={"op": "div"})


def _subtract_line():
    rng = _rng()
    x = np.linspace(0, 10, 150)
    y = 1.0 + 0.35 * x + _gauss(x, 5, 2.5, 1.4) + rng.normal(0, 0.03, x.size)
    return _Spec([_c("Time", x, "X", "min"), _c("Signal", y, unit="mV")], "Peak on a drifting baseline")


def _trace():
    s = np.linspace(0, 3 * np.pi, 30) ** 1.2
    return _Spec([_c("Path X", s * np.cos(s / 2), unit="mm"), _c("Path Y", s * np.sin(s / 2), unit="mm")],
                 "Spiral path of a stylus", pick={"cols": ["Path X", "Path Y"]}, params={"method": "spline"})


def _interp2():
    rng = _rng()
    # The corners are in the data so that the grid, which spans the data, lies inside the points.
    x = np.r_[0.0, 10.0, 0.0, 10.0, rng.uniform(0, 10, 66)]
    y = np.r_[0.0, 0.0, 10.0, 10.0, rng.uniform(0, 10, 66)]
    z = 20 + 5 * np.sin(x / 2) + 3 * np.cos(y / 3)
    return _Spec([_c("X", x, unit="mm"), _c("Y", y, unit="mm"), _c("Z", z, "Z", "um")],
                 "Surface height at scattered probe points", pick={"x": "X", "y": "Y", "z": "Z"})


def _interp3():
    rng = _rng()
    x, y, z = (rng.uniform(0, 10, 80) for _ in range(3))
    f = 300 - 4 * x + 2 * y * 0.5 + 0.3 * z ** 1.5
    return _Spec([_c("X", x, unit="mm"), _c("Y", y, unit="mm"), _c("Z", z, unit="mm"), _c("Temperature", f, unit="C")],
                 "Temperature probed at scattered points in a block",
                 pick={"x": "X", "y": "Y", "z": "Z", "f": "Temperature"})


# Data reduction

def _reduce_group():
    rng = _rng()
    t = np.linspace(0, 60, 200)
    y = 20 + 0.1 * t + rng.normal(0, 0.5, t.size)
    return _Spec([_c("Time", t, "X", "s"), _c("Temperature", y, unit="C")], "Dense temperature log with noise",
                 params={"points": 20})


def _reduce_even():
    rng = _rng()
    t = np.sort(rng.uniform(0, 10, 90))
    y = 100 * np.exp(-t / 5) + rng.normal(0, 1.0, t.size)
    return _Spec([_c("Time", t, "X", "s"), _c("Pressure", y, unit="kPa")], "Unevenly timed pressure readings",
                 params={"subgroup": "inter", "dx": 1.0})


def _reduce_dup():
    rng = _rng()
    dose = np.repeat(np.arange(1.0, 9.0), 3)
    y = 4 * dose + rng.normal(0, 1.2, dose.size)
    return _Spec([_c("Dose", dose, "X", "mg"), _c("Response", y, unit="mm")], "Three readings at each dose",
                 show=("Duplicate X", "Count"))


# Materials

def _stress_strain(elastic_range):
    rng = _rng()
    eps = np.concatenate([np.linspace(0, 0.4, 41), np.linspace(0.4, 12, 160)[1:]])
    elastic = 2000 * np.maximum(eps, 1e-9)
    plastic = 340 + 150 * (1 - np.exp(-eps / 5))
    stress = (elastic ** -12 + plastic ** -12) ** (-1 / 12)
    stress = stress * (1 - 0.2 * np.clip((eps - 8) / 4, 0, None) ** 2) + rng.normal(0, 0.5, eps.size)
    return _Spec([_c("Strain", eps, "X", "%"), _c("Stress", stress, unit="MPa")], "Tensile test of a steel bar",
                 params={"x1": 0.03, "x2": 0.14} if elastic_range else {}, show=("Item", "Value"))


# Statistics

def _batches(names, means, sd, n, story, show):
    rng = _rng()
    return _Spec([_c(name, rng.normal(m, sd, n), unit="MPa") for name, m in zip(names, means)], story, show=show)


def _describe():
    return _batches(("Batch A", "Batch B", "Batch C"), (410, 425, 440), 12, 30, "Strength of three batches",
                    ("Column", "Mean", "Standard Deviation", "N Total"))


def _row_stats():
    return _Spec(_runs()[1:], "Three repeats of a step response, row by row")


def _freq():
    rng = _rng()
    return _Spec([_c("Diameter", rng.normal(25.0, 0.05, 300), unit="mm")], "Diameters of 300 turned shafts",
                 show=("Bin Center", "Count"))


def _discfreq():
    rng = _rng()
    grade = rng.choice(["Low", "Mid", "High"], 80, p=[0.2, 0.5, 0.3])
    return _Spec([_c("Grade", grade)], "Quality grade of 80 parts", show=("Value", "Count", "Percent"))


def _freq2d():
    rng = _rng()
    force = rng.normal(50, 10, 200)
    return _Spec([_c("Force", force, unit="N"), _c("Wear", 0.04 * force + rng.normal(0, 0.3, 200), unit="mm")],
                 "Wear against force on 200 pads")


def _dist():
    return _Spec([], "Diameters of a shaft, normal distribution",
                 params={"dist": "normal", "params": "25, 0.05", "x": 25.08}, show=("Item", "Value"))


def _t1():
    rng = _rng()
    return _Spec([_c("Fill volume", rng.normal(501.5, 2.0, 20), unit="mL")], "Fill volume of 20 bottles, label 500 mL",
                 params={"mu": 500}, show=("p-value", "t Value", "Mean", "Reject H0"))


def _t2():
    rng = _rng()
    return _Spec([_c("Supplier A", rng.normal(50, 3, 15), unit="HRC"), _c("Supplier B", rng.normal(54, 3, 15), unit="HRC")],
                 "Hardness of parts from two suppliers", show=("p-value", "t Value", "Difference", "Reject H0"))


def _paired():
    rng = _rng()
    before = rng.normal(1.2, 0.15, 12)
    after = before - 0.25 + rng.normal(0, 0.05, 12)
    return _Spec([_c("Before", before, unit="um"), _c("After", after, unit="um")],
                 "Roughness of 12 parts before and after polishing",
                 show=("p-value", "t Value", "Difference", "Reject H0"))


def _normality():
    rng = _rng()
    return _Spec([_c("Shaft diameter", rng.normal(25, 0.05, 40), unit="mm"),
                  _c("Repair time", rng.exponential(2.0, 40), unit="h")], "One normal sample and one skewed sample",
                 show=("Column", "Test", "p-value", "Normal"))


def _corr():
    rng = _rng()
    temp = rng.normal(60, 8, 40)
    return _Spec([_c("Temperature", temp, unit="C"), _c("Pressure", 1.2 * temp + rng.normal(0, 4, 40), unit="kPa"),
                  _c("Humidity", rng.normal(45, 6, 40), unit="%")], "Two correlated readings and one independent",
                 show=("Column A", "Column B", "Coefficient", "p-value"))


def _outlier(show):
    values = [10.1, 10.3, 9.9, 10.2, 10.0, 10.4, 10.1, 13.6]
    return _Spec([_c("Reading", values, unit="mm")], "Eight readings with one suspect value", show=show)


def _anova1():
    rng = _rng()
    return _Spec([_c(f"Alloy {k}", rng.normal(m, 6, 12), unit="MPa") for k, m in zip("ABC", (300, 312, 330))],
                 "Strength of three alloys", show=("Source", "F Value", "p-value", "DF"))


def _anova2():
    rng = _rng()
    temp, cat, y = [], [], []
    for t, dt in (("Low", 0.0), ("High", 8.0)):
        for k, dc in (("A", 0.0), ("B", 4.0), ("C", 9.0)):
            for _ in range(3):
                temp.append(t)
                cat.append(k)
                y.append(70 + dt + dc + (3 if (t, k) == ("High", "C") else 0) + rng.normal(0, 1.2))
    return _Spec([_c("Yield", y, unit="%"), _c("Temperature level", temp), _c("Catalyst", cat)],
                 "Yield at two temperatures and three catalysts",
                 pick={"y": "Yield", "fa": "Temperature level", "fb": "Catalyst"},
                 show=("Source", "F Value", "p-value", "DF"))


def _clusters(n=15):
    rng = _rng()
    centers = ((2.0, 3.0), (6.0, 7.0), (9.0, 2.5))
    pts = np.vstack([rng.normal(c, 0.6, (n, 2)) for c in centers])
    return pts[:, 0], pts[:, 1]


def _hcluster():
    a, b = _clusters(10)
    return _Spec([_c("Width", a, unit="mm"), _c("Length", b, unit="mm")], "Three groups of small parts",
                 show=("Step", "Distance", "Size"))


def _kmeans():
    a, b = _clusters()
    return _Spec([_c("Width", a, unit="mm"), _c("Length", b, unit="mm")], "Three groups of parts",
                 show=("Cluster", "Size", "Center Width", "Center Length"))


def _pca():
    rng = _rng()
    f1, f2 = rng.normal(0, 1, 40), rng.normal(0, 1, 40)
    cols = [_c("Hardness", 60 + 5 * f1 + rng.normal(0, 1, 40), unit="HRC"),
            _c("Strength", 500 + 40 * f1 + rng.normal(0, 8, 40), unit="MPa"),
            _c("Conductivity", 30 + 4 * f2 + rng.normal(0, 1, 40), unit="MS/m"),
            _c("Density", 7.8 - 0.3 * f2 + rng.normal(0, 0.1, 40), unit="g/cm3")]
    return _Spec(cols, "Four properties of 40 alloy samples driven by two factors",
                 show=("Component", "Eigenvalue", "Explained Variance", "Cumulative Variance"))


def _lda():
    rng = _rng()
    names, width, length = [], [], []
    for name, (w, l) in (("Type 1", (5.0, 3.0)), ("Type 2", (6.5, 4.5)), ("Type 3", (4.0, 5.5))):
        names += [name] * 20
        width += list(rng.normal(w, 0.5, 20))
        length += list(rng.normal(l, 0.5, 20))
    return _Spec([_c("Type", names), _c("Width", width, unit="mm"), _c("Length", length, unit="mm")],
                 "Three part types told apart by two sizes", pick={"g": "Type", "cols": ["Width", "Length"]},
                 show=("Item", "Value"))


def _pls():
    rng = _rng()
    base = rng.normal(0, 1, 40)
    x1 = base + rng.normal(0, 0.3, 40)
    x2 = 0.7 * base + rng.normal(0, 0.3, 40)
    x3 = rng.normal(0, 1, 40)
    y = 2 * x1 + x2 - 0.5 * x3 + rng.normal(0, 0.3, 40)
    return _Spec([_c("Octane", y), _c("Band 1", x1), _c("Band 2", x2), _c("Band 3", x3)],
                 "Fuel octane predicted from three spectral bands", pick={"y": "Octane", "xs": ["Band 1", "Band 2", "Band 3"]},
                 show=("Variable", "Coefficient"))


def _corrmatrix():
    rng = _rng()
    temp = rng.normal(60, 8, 40)
    cols = [_c("Temperature", temp), _c("Pressure", 1.2 * temp + rng.normal(0, 4, 40)),
            _c("Flow", 30 - 0.4 * temp + rng.normal(0, 3, 40)), _c("Humidity", rng.normal(45, 6, 40))]
    return _Spec(cols, "Four process readings", show=("Variable", "Temperature", "Pressure", "Flow", "Humidity"))


def _normalize():
    rng = _rng()
    x = np.linspace(0, 10, 150)
    y = 120 + _gauss(x, 5, 800, 1.5) + rng.normal(0, 5, x.size)
    return _Spec([_c("Time", x, "X", "s"), _c("Intensity", y, unit="counts")], "Pulse of light on a dark offset")


# DOE

def _design(make, params, responses):
    """A design table made by the Create Design command, with synthetic responses in place of the empty one.
    `responses` maps a column name to a function of the coded factors."""
    made = make(params)
    rng = _rng()
    coded = doe.from_meta(made.meta["doe"]).coded
    cols = made.columns[:-1]
    for name, fn in responses.items():
        cols.append(_c(name, fn(coded) + rng.normal(0, 0.4, len(coded))))
    return cols, made.meta


def _full(levels, replicates):
    return {"factors": 3, "names": "Temperature, Pressure, Time", "levels": levels, "replicates": replicates}


_LEVELS = "150/200, 1/3, 10/30"


def _yield_model(c):
    return 70 + 6 * c[:, 0] + 3 * c[:, 1] - 1.5 * c[:, 2] + 4 * c[:, 0] * c[:, 1]


def _factorial_spec(show, replicates=1, story="Yield of a 2-level, 3-factor experiment"):
    cols, meta = _design(doe_ops._make_full, _full(_LEVELS, replicates), {"Response": _yield_model})
    return _Spec(cols, story, show=show, meta=meta, sheet="Design")


def _factorial():
    return _factorial_spec(("Term", "Effect", "Coefficient"), 2)


def _pareto():
    return _factorial_spec(("Term", "Absolute Effect", "Item", "Value"), 2)


def _main():
    return _factorial_spec(("Temperature Level", "Temperature Mean", "Pressure Level", "Pressure Mean"))


def _inter():
    return _factorial_spec(())


def _taguchi_an():
    params = {"array": "L9", "factors": 4, "names": "Speed, Feed, Depth, Coolant", "levels": ""}
    made = doe_ops._make_taguchi(params)
    coded = doe.from_meta(made.meta["doe"]).coded
    rng = _rng()
    base = 80 + 12 * coded[:, 0] + 5 * coded[:, 1] ** 2 - 4 * coded[:, 2] + 1 * coded[:, 3]
    cols = made.columns[:-1] + [_c("Response", base + rng.normal(0, 1.5, len(base))),
                                _c("Response 2", base + rng.normal(0, 1.5, len(base)))]
    return _Spec(cols, "Strength of welds from an L9 array", meta=made.meta, sheet="Design",
                 show=("Summary Factor", "Delta", "Rank", "Best Level"))


def _surface_model(c):
    return 80 + 4 * c[:, 0] + 2 * c[:, 1] - 3 * c[:, 0] ** 2 - 2 * c[:, 1] ** 2 + 1.5 * c[:, 0] * c[:, 1]


def _cost_model(c):
    return 40 + 5 * c[:, 0] + 3 * c[:, 1] + 2 * c[:, 0] ** 2


def _ccd_spec(show, params=None, responses=None, story="Yield of a 2-factor central composite design"):
    ccd = {"factors": 2, "kind": "rotatable", "center_points": 5, "names": "Temperature, Time", "ranges": "150/190, 30/60"}
    cols, meta = _design(doe_ops._make_ccd, ccd, responses or {"Response": _surface_model})
    return _Spec(cols, story, params=params or {}, show=show, meta=meta, sheet="Design")


def _rsm():
    return _ccd_spec(("Term", "Coefficient"))


def _surface():
    return _ccd_spec(("Grid Temperature", "Grid Time", "Predicted"))


def _optimum():
    return _ccd_spec(("Factor", "Actual", "Value"))


def _desirability():
    return _ccd_spec(("Response", "Predicted", "Desirability", "Value"), {"goals": "max, min"},
                     {"Response": _surface_model, "Cost": _cost_model},
                     "Yield and cost of a 2-factor central composite design")


# Reliability

def _bearings():
    rng = _rng()
    life = 1200 * rng.weibull(2.2, 25)
    cap = 1500.0
    return np.minimum(life, cap), (life > cap).astype(float)


def _life_spec(show, params=None):
    t, c = _bearings()
    return _Spec([_c("Hours to failure", t, unit="h"), _c("Censor", c)], "Bearing lives, some units still running",
                 pick={"t": "Hours to failure", "c": "Censor"}, params=params or {}, show=show)


def _weibull():
    return _life_spec(("Parameter", "Estimate", "Lower CL", "Upper CL"))


def _compare():
    return _life_spec(("Distribution", "AIC", "Delta AIC", "Anderson-Darling"))


def _probplot():
    return _life_spec(("Parameter", "Estimate", "Lower CL", "Upper CL"))


def _rhplot():
    return _life_spec(("Time", "Reliability R(t)"), {"plot": "reliability"})


def _alt():
    rng = _rng()
    temp, hours = [], []
    for level, scale in ((60, 4200.0), (90, 560.0), (120, 100.0)):
        temp += [float(level)] * 8
        hours += list(scale * rng.weibull(3.0, 8))
    return _Spec([_c("Temperature", temp, unit="C"), _c("Hours to failure", hours, unit="h")],
                 "Capacitor lives at three oven temperatures", pick={"s": "Temperature", "t": "Hours to failure"},
                 params={"use_stress": 40}, show=("Parameter", "Estimate", "Lower CL", "Upper CL"))


def _basquin():
    rng = _rng()
    stress = np.repeat([250.0, 300.0, 350.0, 400.0, 450.0, 500.0], 5)
    cycles = 10 ** (20.6 - 6 * np.log10(stress) + rng.normal(0, 0.15, stress.size))
    runout = (cycles > 1e6).astype(float)
    cycles = np.minimum(cycles, 1e6)
    return _Spec([_c("Stress amplitude", stress, unit="MPa"), _c("Cycles", cycles), _c("Runout", runout)],
                 "Fatigue life of steel specimens at six stress levels",
                 pick={"s": "Stress amplitude", "n": "Cycles", "ro": "Runout"}, show=("Parameter", "Value"))


def _staircase():
    rng = _rng()
    strength = rng.normal(340, 12, 24)
    level, stress, failed = 350.0, [], []
    for s in strength:
        stress.append(level)
        fail = s < level
        failed.append(float(fail))
        level += -10.0 if fail else 10.0
    return _Spec([_c("Stress", stress, unit="MPa"), _c("Failed", failed)], "Up-and-down test of a fatigue limit, 10 MPa steps",
                 pick={"s": "Stress", "f": "Failed"}, show=("Item", "Value"))


def _logistic():
    rng = _rng()
    stress = np.repeat([320.0, 340.0, 360.0, 380.0, 400.0], 8)
    failed = (rng.normal(360, 25, stress.size) < stress).astype(float)
    return _Spec([_c("Stress", stress, unit="MPa"), _c("Failed", failed)], "Failures and runouts at five stress levels",
                 pick={"s": "Stress", "f": "Failed"}, show=("Item", "Value", "Lower CL", "Upper CL"))


def _degrade():
    rng = _rng()
    rates = 0.04 * np.exp(rng.normal(0, 0.25, 10))
    t = np.tile(np.arange(10.0, 130.0, 10.0), 10)
    unit = np.repeat([f"U{k + 1}" for k in range(10)], 12)
    y = np.repeat(rates, 12) * t + rng.normal(0, 0.05, t.size)
    return _Spec([_c("Unit", unit), _c("Time", t, unit="h"), _c("Crack length", y, unit="mm")],
                 "Crack growth of 10 units, failure at 5 mm", pick={"u": "Unit", "t": "Time", "y": "Crack length"},
                 params={"threshold": 5.0}, show=("Unit", "Pseudo Life", "Parameter", "Estimate"))


def _growth():
    rng = _rng()
    times = np.sort(1000 * rng.uniform(0, 1, 15) ** (1 / 0.6))
    return _Spec([_c("Failure time", times, unit="h")], "Failures of a system during development",
                 params={"end": 1000.0}, show=("Parameter", "Estimate", "Lower CL", "Upper CL"))


def _system():
    t = np.linspace(0, 2000, 100)
    cols = [_c("Time", t, "X", "h")]
    cols += [_c(f"Pump {k + 1}", np.exp(-t / life)) for k, life in enumerate((1000.0, 800.0, 1500.0))]
    return _Spec(cols, "Three pumps, two of them must work", params={"structure": "kofn", "k": 2})


_BUILDERS = {
    "fit.linear": _fit_linear, "fit.poly": _fit_poly, "fit.nl": _fit_nl, "fit.user": _fit_user,
    "fit.multi": _fit_multi, "fit.global": _fit_global, "fit.simulate": _simulate,
    "signal.smooth": _smooth, "signal.fft": _fft, "signal.ifft": _ifft, "signal.fft_filter": _fft_filter,
    "signal.conv": _conv, "signal.deconv": _deconv, "signal.corr": _signal_corr, "signal.interp": _signal_interp,
    "peaks.baseline": _baseline, "signal.envelope": _envelope,
    "calc.integrate": _integrate, "calc.diff": _diff, "calc.polygon": _polygon,
    "peaks.find": lambda: _spectrum(("Peak", "X", "Height", "Row")),
    "peaks.integrate": lambda: _spectrum(("Peak", "Center", "Height", "Area", "FWHM")),
    "peaks.fwhm": lambda: _spectrum(("Peak", "Center", "Height", "FWHM")),
    "peaks.fit": lambda: _spectrum(("Peak", "Center", "Height", "Area", "FWHM")),
    "curve.average": _average, "curve.merge": _merge, "curve.math": _curve_math, "curve.column_math": _column_math,
    "curve.subtract_line": _subtract_line, "curve.trace": _trace, "curve.interp2": _interp2,
    "curve.interp3": _interp3, "curve.normalize": _normalize,
    "reduce.group": _reduce_group, "reduce.even": _reduce_even, "reduce.dup": _reduce_dup,
    "materials.modulus": lambda: _stress_strain(True),
    "materials.yield": lambda: _stress_strain(True),
    "materials.tensile": lambda: _stress_strain(False),
    "materials.toughness": lambda: _stress_strain(False),
    "stats.describe": _describe, "stats.row_stats": _row_stats, "stats.freq": _freq, "stats.discfreq": _discfreq,
    "stats.freq2d": _freq2d, "stats.dist": _dist, "stats.t1": _t1, "stats.t2": _t2, "stats.paired": _paired,
    "stats.normality": _normality, "stats.corr": _corr,
    "stats.grubbs": lambda: _outlier(("Item", "Value", "Result")),
    "stats.qtest": lambda: _outlier(("Item", "Value", "Result")),
    "stats.anova1": _anova1, "stats.anova2": _anova2, "stats.pca": _pca, "stats.hcluster": _hcluster,
    "stats.kmeans": _kmeans, "stats.lda": _lda, "stats.pls": _pls, "stats.corrmatrix": _corrmatrix,
    "doe.factorial": _factorial, "doe.taguchi_an": _taguchi_an, "doe.rsm": _rsm, "doe.main": _main,
    "doe.inter": _inter, "doe.pareto": _pareto, "doe.surface": _surface, "doe.optimum": _optimum,
    "doe.desirability": _desirability,
    "rel.weibull": _weibull, "rel.compare": _compare, "rel.probplot": _probplot, "rel.rhplot": _rhplot,
    "rel.alt": _alt, "rel.basquin": _basquin, "rel.staircase": _staircase, "rel.logistic": _logistic,
    "rel.degrade": _degrade, "rel.growth": _growth, "rel.system": _system,
}


_FACTORS = "Temperature, Pressure, Time"

# An analysis that makes a design reads no data, so its example is the settings to make it with. The first factor
# has the most levels, so the picture of its first two factors is a grid and not four corners.
_MAKE_PARAMS = {
    "doe.full": {"factors": 3, "names": _FACTORS, "levels": "150/175/200, 1/2/3, 10/30"},
    "doe.frac": {"factors": 4, "names": _FACTORS + ", Speed", "ranges": "150/200, 1/3, 10/30, 800/1200"},
    "doe.taguchi": {"array": "L9", "factors": 4, "names": "Speed, Feed, Depth, Coolant",
                    "levels": "800/1000/1200, 0.1/0.2/0.3, 1/2/3, 5/10/15"},
    "doe.ccd": {"factors": 2, "names": "Temperature, Time", "ranges": "150/190, 30/60", "center_points": 5},
    "doe.bbd": {"factors": 3, "names": _FACTORS, "ranges": "150/200, 1/3, 10/30"},
}


def make_params(op):
    """The example settings of an analysis that makes a design: factor names and levels or ranges a reader
    understands. Empty for any other analysis."""
    return dict(_MAKE_PARAMS.get(op.id, {})) if op.make is not None else {}


def _generic_sheet(op):
    """A noisy trend for an analysis without a builder of its own."""
    rng = _rng()
    x = np.linspace(0.0, 10.0, 120)
    y = 0.6 * x + 1 + rng.normal(0, 0.18, x.size)
    return Sheet("Sample", [Column("X", x, role="X"), Column("A", y)])


ELASTIC_FROM, ELASTIC_TO, ELASTIC_AT = 0.10, 0.40, 0.25


def _elastic_spots(x_col, y_col):
    """The strain where the stress first reaches 10 %, 40 % and 25 % of its peak, on the way up to the peak.
    A stress-strain curve is straight there whatever the units of strain, while a share of the strain range
    is not: a test that runs to 12 % strain leaves the straight part before 0.2 %. None without a rising curve."""
    if y_col is None:
        return None
    x = np.asarray(x_col.values, dtype=float)
    y = np.asarray(y_col.values, dtype=float)[:len(x)]
    x = x[:len(y)]
    good = np.isfinite(x) & np.isfinite(y)
    x, y = x[good], y[good]
    if x.size < 3:
        return None
    top = int(np.argmax(y))
    peak = float(y[top])
    if top < 2 or peak <= 0:
        return None
    rising_x, rising_y = x[:top + 1], y[:top + 1]
    out = {}
    for key, share in (("x1", ELASTIC_FROM), ("x2", ELASTIC_TO), ("at", ELASTIC_AT)):
        out[key] = float(rising_x[int(np.argmax(rising_y >= share * peak))])
    return out if out["x2"] > out["x1"] else None


def mark_params(op, chosen):
    """Values for the X marks the analysis needs, inside the X range of its input."""
    params = {}
    x = chosen.get("x")
    if x is None or not op.marks:
        return params
    values = np.asarray(x.values, dtype=float)
    values = values[np.isfinite(values)]
    if not values.size:
        return params
    lo, hi = float(values.min()), float(values.max())
    spots = _elastic_spots(x, chosen.get("y")) if op.id.startswith("materials.") else None
    if spots is None:
        a, b, at = (0.02, 0.10, 0.06) if op.id.startswith("materials.") else (0.2, 0.6, 0.4)
        spots = {"x1": lo + a * (hi - lo), "x2": lo + b * (hi - lo), "at": lo + at * (hi - lo)}
    for f in op.fields:
        if f.key in op.marks and f.need and f.key in spots:
            params[f.key] = spots[f.key]
    return params


def _chosen(op, spec, book, sheet):
    chosen = default_inputs(op, _Source(book, sheet))
    by_name = {c.name: c for c in sheet.columns}
    for key, names in spec.pick.items():
        chosen[key] = [by_name[n] for n in names] if isinstance(names, list) else by_name[names]
    return chosen


def build(op):
    if op.make is not None:
        return None
    builder = _BUILDERS.get(op.id)
    if builder is None:
        spec = _Spec(_generic_sheet(op).columns, "")
    else:
        spec = builder()
    sheet = Sheet(spec.sheet, spec.cols)
    book = Book("Sample", [sheet], meta=spec.meta)
    project = Project(Folder("Sample", [book]))
    chosen = _chosen(op, spec, book, sheet)
    params = {**mark_params(op, chosen), **spec.params}
    return Sample(project, book, sheet, chosen, params, spec.show, spec.story)
