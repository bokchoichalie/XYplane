"""QtCore without Qt: objects, signals, timers, events, item models and the small value classes."""

import inspect
import itertools
import math
import time
import types
import weakref
from pathlib import Path

from ._base import Qt, QEnum, QtBase, QtMeta

# What nothing implements yet. A missing setter must not stop the program, so unknown calls are absorbed and
# their names are kept here for review.
UNIMPLEMENTED = {}


def note_unimplemented(owner, name):
    key = f"{owner}.{name}"
    UNIMPLEMENTED[key] = UNIMPLEMENTED.get(key, 0) + 1


class _Null:
    """The result of a call nothing implements. It absorbs calls and attribute reads, and reads as 0, "", an
    empty list and False."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = object.__new__(cls)
        return cls._instance

    def __call__(self, *args, **kwargs):
        return self

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self

    def __bool__(self):
        return False

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0

    def __int__(self):
        return 0

    __index__ = __int__

    def __float__(self):
        return 0.0

    def __str__(self):
        return ""

    def __repr__(self):
        return "Null"

    def __eq__(self, other):
        return other is self or other is None or other == 0

    def __hash__(self):
        return 0

    def __lt__(self, other):
        return 0 < other

    def __gt__(self, other):
        return 0 > other

    def __le__(self, other):
        return 0 <= other

    def __ge__(self, other):
        return 0 >= other

    def _num(self, other):
        return other

    def _zero(self, other):
        return 0

    __add__ = __radd__ = __sub__ = _num
    __mul__ = __rmul__ = __truediv__ = __floordiv__ = _zero

    def __rsub__(self, other):
        return other

    def __neg__(self):
        return 0

    def __or__(self, other):
        return other

    __ror__ = __or__

    def __and__(self, other):
        return 0

    __rand__ = __and__

    def __getitem__(self, key):
        return self

    def __contains__(self, item):
        return False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


Null = _Null()


class StubMeta(QtMeta):
    """Class attributes that no enum explains (static helpers such as QFileDialog.getOpenFileName) are absorbed."""

    def __getattr__(cls, name):
        try:
            return QtMeta.__getattr__(cls, name)
        except AttributeError:
            if name.startswith("_"):
                raise
            note_unimplemented(cls.__name__, name)
            return Null


class Stub(QtBase, metaclass=StubMeta):
    """A class the browser build does not implement. It can be subclassed, made and called; every unknown
    member is absorbed."""

    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return QtBase.__getattr__(self, name)
        except AttributeError:
            note_unimplemented(type(self).__name__, name)
            return Null


def make_stub(name, module):
    cls = StubMeta(name, (Stub,), {"__module__": module})
    return cls


# Signals

def _accepted_args(slot):
    """How many positional arguments `slot` takes, or None for any number. Qt drops the arguments a slot
    does not take, so `clicked.connect(lambda: ...)` works for a signal that carries a value."""
    try:
        params = inspect.signature(slot).parameters.values()
    except (TypeError, ValueError):
        return None
    count = 0
    for p in params:
        if p.kind is p.VAR_POSITIONAL:
            return None
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD):
            count += 1
    return count


class Connection:
    def __init__(self, signal, slot):
        self.signal, self.slot = signal, slot


class _Link:
    """One connection. A method is kept as its function and a weak reference to its object, a signal as its
    name and a weak reference to its owner: as in PySide, a connection does not keep its receiver and ends
    with it."""

    __slots__ = ("call", "count", "ref", "func", "name", "tracked")

    def __init__(self, slot):
        self.ref = self.func = None
        self.name = ""
        target = None
        if isinstance(slot, BoundSignal):
            self.call, self.count = slot.emit, None
            target, self.name = slot._owner, slot._name
        else:
            self.call, self.count = slot, _accepted_args(slot)
            if isinstance(slot, types.MethodType):
                target, self.func, self.name = slot.__self__, slot.__func__, slot.__func__.__name__
        if target is not None:
            try:
                self.ref = weakref.ref(target)
            except TypeError:
                target = None
            else:
                self.call = None
        self.tracked = isinstance(target, QObject)

    def matches(self, slot):
        if self.ref is None:
            return self.call == (slot.emit if isinstance(slot, BoundSignal) else slot)
        target = self.ref()
        if isinstance(slot, BoundSignal):
            return self.func is None and slot._owner is target and slot._name == self.name
        return self.func is not None and getattr(slot, "__self__", None) is target and slot.__func__ is self.func


class BoundSignal:
    def __init__(self, owner, name):
        self._owner = owner
        self._name = name
        self._slots = []

    def connect(self, slot, *_type):
        self._slots.append(_Link(slot))
        return Connection(self, slot)

    def disconnect(self, slot=None):
        if isinstance(slot, Connection):
            slot = slot.slot
        if slot is None:
            self._slots.clear()
            return True
        for link in self._slots:
            if link.matches(slot):
                self._slots.remove(link)
                return True
        return False

    def emit(self, *args):
        owner = self._owner
        if owner is not None and getattr(owner, "_signals_blocked", False):
            return
        for link in list(self._slots):
            ref = link.ref
            if ref is None:
                call, count = link.call, link.count
                call(*args) if count is None or count >= len(args) else call(*args[:count])
                continue
            receiver = ref()
            if receiver is None or (link.tracked and receiver.__dict__.get("_deleted")):
                if link in self._slots:
                    self._slots.remove(link)
                continue
            func = link.func
            if func is None:
                call, count = getattr(receiver, link.name).emit, None
            else:
                # A method is looked up by its name when the signal fires, as Qt does for a slot of a
                # QObject: one replaced on the object after the connection is the one that runs.
                call, count = getattr(receiver, link.name, None), link.count
                if call is None:
                    call = types.MethodType(func, receiver)
                elif getattr(call, "__func__", call) is not func:
                    count = _accepted_args(call)
            if not link.tracked:
                call(*args) if count is None or count >= len(args) else call(*args[:count])
                continue
            state = receiver.__dict__
            before = state.get("_q_sender")
            state["_q_sender"] = owner
            try:
                call(*args) if count is None or count >= len(args) else call(*args[:count])
            finally:
                state["_q_sender"] = before
    def __call__(self, *args):
        self.emit(*args)


class Signal:
    """Declared in a class body as in Qt; each object gets its own BoundSignal on first use."""

    def __init__(self, *types, name=None, arguments=None):
        self._name = name

    def __set_name__(self, owner, name):
        self._name = name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        signals = obj.__dict__.get("_bound_signals")
        if signals is None:
            signals = obj.__dict__["_bound_signals"] = {}
        bound = signals.get(self._name)
        if bound is None:
            bound = signals[self._name] = BoundSignal(obj, self._name)
        return bound


SignalInstance = BoundSignal


def Slot(*types, **kwargs):
    def wrap(fn):
        return fn
    return wrap


class Property:
    def __init__(self, type_=None, fget=None, fset=None, *args, **kwargs):
        self.fget, self.fset = fget, fset

    def __call__(self, fget):
        self.fget = fget
        return self

    def setter(self, fset):
        self.fset = fset
        return self

    def __get__(self, obj, objtype=None):
        return self if obj is None else self.fget(obj)

    def __set__(self, obj, value):
        if self.fset is not None:
            self.fset(obj, value)


class QObject(QtBase):
    destroyed = Signal(object)
    objectNameChanged = Signal(str)

    def __init__(self, parent=None, *args, **kwargs):
        self._parent = None
        self._children = []
        self._deleted = False
        self._signals_blocked = False
        self._object_name = ""
        self._q_props = {}
        self._event_filters = []
        if isinstance(parent, QObject):
            self.setParent(parent)

    def parent(self):
        return self._parent

    def setParent(self, parent, *flags):
        old = self.__dict__.get("_parent")
        if old is parent:
            return
        if old is not None and self in old._children:
            old._children.remove(self)
        self._parent = parent if isinstance(parent, QObject) else None
        if self._parent is not None:
            self._parent._children.append(self)

    def children(self):
        return list(self._children)

    def findChildren(self, kind=object, name=None, *options):
        found = []
        for child in self._children:
            if isinstance(child, kind) and (not name or child.objectName() == name):
                found.append(child)
            found.extend(child.findChildren(kind, name))
        return found

    def findChild(self, kind=object, name=None, *options):
        found = self.findChildren(kind, name)
        return found[0] if found else None

    def objectName(self):
        return self._object_name

    def setObjectName(self, name):
        self._object_name = str(name)

    def setProperty(self, name, value):
        self._q_props[str(name)] = value
        return True

    def property(self, name):
        return self._q_props.get(str(name))

    def dynamicPropertyNames(self):
        return list(self._q_props)

    def blockSignals(self, block):
        old = self._signals_blocked
        self._signals_blocked = bool(block)
        return old

    def signalsBlocked(self):
        return self._signals_blocked

    def __getattr__(self, name):
        # A Qt member nothing implements yet must not stop the program. Qt names are camelCase and the
        # application's own names are not, so only camelCase names are absorbed: `getattr(editor, "book", None)`
        # still tells the truth.
        if name[:1] == "_":
            raise AttributeError(name)
        if name[:1].isupper():
            return QtBase.__getattr__(self, name)
        if "_" not in name and name != name.lower():
            note_unimplemented(type(self).__name__, name)
            return Null
        raise AttributeError(f"{type(self).__name__} has no attribute {name!r}")

    def deleteLater(self):
        if _deferred_delete is not None:
            _deferred_delete(self)
        else:
            self._delete()

    def _delete(self):
        if self.__dict__.get("_deleted"):
            return
        self._deleted = True
        for handle in self.__dict__.pop("_q_waits", ()):
            _scheduler.clear_timeout(handle)
        for child in list(self.__dict__.get("_children", ())):
            child._delete()
        try:
            self.destroyed.emit(self)
        finally:
            self.setParent(None)

    def installEventFilter(self, obj):
        if obj not in self._event_filters:
            self._event_filters.append(obj)

    def removeEventFilter(self, obj):
        if obj in self._event_filters:
            self._event_filters.remove(obj)

    def eventFilter(self, obj, event):
        return False

    def event(self, event):
        return False

    def sender(self):
        return self.__dict__.get("_q_sender")

    def thread(self):
        return QThread.currentThread()

    def moveToThread(self, thread):
        pass

    def inherits(self, name):
        return any(k.__name__ == name for k in type(self).__mro__)

    def metaObject(self):
        return Null

    def tr(self, text, *args):
        return text

    def startTimer(self, interval, *args):
        return 0

    def killTimer(self, timer_id):
        pass

    def isWidgetType(self):
        return False


def is_valid(obj):
    return obj is not None and not getattr(obj, "_deleted", False)


# The GUI layer queues deleteLater until the current event is done, as Qt's event loop does. Without it an
# object is deleted at once.
_deferred_delete = None


def set_deferred_delete(fn):
    global _deferred_delete
    _deferred_delete = fn


class QSignalBlocker:
    def __init__(self, obj):
        self._obj = obj
        self._old = obj.blockSignals(True)

    def unblock(self):
        self._obj.blockSignals(self._old)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.unblock()
        return False


# Timers. The host (the browser page, or a test) supplies the clock.

class _ManualScheduler:
    """Timers for a run without an event loop: nothing fires until `run_timers` is called."""

    def __init__(self):
        self._ids = itertools.count(1)
        self.pending = {}

    def set_timeout(self, fn, ms):
        handle = next(self._ids)
        self.pending[handle] = (time.monotonic() + ms / 1000.0, fn)
        return handle

    def clear_timeout(self, handle):
        self.pending.pop(handle, None)


_scheduler = _ManualScheduler()


def set_scheduler(scheduler):
    """`scheduler.set_timeout(fn, ms) -> handle` and `scheduler.clear_timeout(handle)`."""
    global _scheduler
    _scheduler = scheduler


def run_timers(limit=1000, force=True):
    """Fire the pending timers of the manual scheduler in time order. With `force` every pending timer fires
    at once, whatever its delay. Returns how many fired."""
    fired = 0
    if not isinstance(_scheduler, _ManualScheduler):
        return 0
    while _scheduler.pending and fired < limit:
        handle = min(_scheduler.pending, key=lambda h: _scheduler.pending[h][0])
        due, fn = _scheduler.pending[handle]
        if not force and due > time.monotonic():
            break
        del _scheduler.pending[handle]
        fn()
        fired += 1
    return fired


def _weakly(method):
    """A scheduler callback that does not keep the object of `method`: as in Qt, a running timer ends with its
    object and never keeps the window that owns it."""
    ref = weakref.WeakMethod(method)

    def fire():
        call = ref()
        if call is not None:
            call()

    return fire


class QTimer(QObject):
    timeout = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._interval = 0
        self._single = False
        self._handle = None

    def setInterval(self, ms):
        self._interval = int(ms)

    def interval(self):
        return self._interval

    def setSingleShot(self, single):
        self._single = bool(single)

    def isSingleShot(self):
        return self._single

    def setTimerType(self, kind):
        pass

    def isActive(self):
        return self._handle is not None

    def remainingTime(self):
        return self._interval if self._handle is not None else -1

    def start(self, ms=None):
        if ms is not None:
            self._interval = int(ms)
        self.stop()
        self._handle = _scheduler.set_timeout(_weakly(self._fire), self._interval)

    def stop(self):
        if self._handle is not None:
            _scheduler.clear_timeout(self._handle)
            self._handle = None

    def _fire(self):
        self._handle = None
        if self._deleted:
            return
        if not self._single:
            self._handle = _scheduler.set_timeout(_weakly(self._fire), self._interval)
        self.timeout.emit()

    def _delete(self):
        self.stop()
        super()._delete()

    @staticmethod
    def singleShot(ms, *args):
        fn = args[-1]
        receiver = args[0] if len(args) > 1 and isinstance(args[0], QObject) else None
        if receiver is None:
            _scheduler.set_timeout(fn, int(ms))
        else:
            _call_later_for(receiver, fn, int(ms))


def _call_later_for(receiver, fn, ms):
    """Run `fn` after `ms` for `receiver`. The wait ends with the object, as in Qt: a deleted receiver drops it,
    and with it what `fn` holds."""
    waits = receiver.__dict__.setdefault("_q_waits", set())

    def fire():
        waits.discard(handle)
        if is_valid(receiver):
            fn()
    handle = _scheduler.set_timeout(fire, ms)
    waits.add(handle)


# The GUI layer gives the clock and the nested loop; this module may not import it. `now` returns the ms of the
# page clock, or None while no page is attached.
_loop_run = None
_loop_process = None
_clock = None


def set_loop_runner(run, process, now=None):
    """`run(done)` runs a nested event loop until `done()` is true, `process()` handles what is due without
    waiting, `now()` is the GUI clock in ms (None without a page)."""
    global _loop_run, _loop_process, _clock
    _loop_run, _loop_process, _clock = run, process, now


def now_ms():
    """The clock of the GUI when one runs, else the system clock, in ms."""
    if _clock is not None:
        value = _clock()
        if value is not None:
            return float(value)
    return time.monotonic() * 1000.0


def _run_nested(done):
    if _loop_run is not None and _clock is not None and _clock() is not None:
        _loop_run(done)
        return
    # No page: only the manual timers can end the wait.
    while not done():
        if not run_timers(limit=1, force=True):
            break


def _process_pending():
    if _loop_process is not None:
        _loop_process()
    else:
        run_timers(force=False)


class QElapsedTimer(QtBase):
    def __init__(self):
        self._t = now_ms()

    def start(self):
        self._t = now_ms()

    def restart(self):
        elapsed = self.elapsed()
        self._t = now_ms()
        return elapsed

    def elapsed(self):
        return int(now_ms() - self._t)

    def nsecsElapsed(self):
        return int((now_ms() - self._t) * 1000000)

    def hasExpired(self, timeout):
        return self.elapsed() > timeout

    def isValid(self):
        return self._t is not None

    def invalidate(self):
        self._t = None


# Events

class QEvent(QtBase):
    def __init__(self, kind=None, *args):
        self._type = kind
        self._accepted = True

    def type(self):
        return self._type

    def accept(self):
        self._accepted = True

    def ignore(self):
        self._accepted = False

    def isAccepted(self):
        return self._accepted

    def setAccepted(self, accepted):
        self._accepted = bool(accepted)

    def spontaneous(self):
        return True


# Threads run their work at once on the one thread the browser gives to Python.

class QThread(QObject):
    started = Signal()
    finished = Signal()
    _current = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = False

    @staticmethod
    def currentThread():
        if QThread._current is None:
            QThread._current = QThread()
        return QThread._current

    def start(self, *args):
        self._running = True
        self.started.emit()
        try:
            self.run()
        finally:
            self._running = False
            self.finished.emit()

    def run(self):
        pass

    def quit(self):
        pass

    exit = terminate = requestInterruption = quit

    def wait(self, *args):
        return True

    def isRunning(self):
        return self._running

    def isFinished(self):
        return not self._running

    def isInterruptionRequested(self):
        return False

    @staticmethod
    def msleep(ms):
        pass

    @staticmethod
    def idealThreadCount():
        return 1


class QRunnable(QtBase):
    def __init__(self):
        self._auto_delete = True

    def run(self):
        pass

    def setAutoDelete(self, on):
        self._auto_delete = bool(on)

    def autoDelete(self):
        return self._auto_delete


class QThreadPool(QObject):
    _global = None

    @staticmethod
    def globalInstance():
        if QThreadPool._global is None:
            QThreadPool._global = QThreadPool()
        return QThreadPool._global

    def start(self, runnable, priority=0):
        # The work runs from the event loop, not inside this call: the caller goes on to open its progress
        # dialog or start its wait loop first, as it does when a real thread takes the work.
        run = runnable if callable(runnable) and not isinstance(runnable, QRunnable) else runnable.run
        self._pending = getattr(self, "_pending", 0) + 1

        def work():
            try:
                run()
            finally:
                self._pending -= 1
        _scheduler.set_timeout(work, 0)

    def tryStart(self, runnable):
        self.start(runnable)
        return True

    def waitForDone(self, *args):
        return True

    def setMaxThreadCount(self, n):
        pass

    def maxThreadCount(self):
        return 1

    def activeThreadCount(self):
        return getattr(self, "_pending", 0)

    def clear(self):
        pass


# Nested event loops

class QEventLoop(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = False
        self._exit = False
        self._code = 0

    def exec(self, flags=None):
        if self._running:
            return -1
        self._running = True
        self._exit = False
        self._code = 0
        try:
            _run_nested(lambda: self._exit or self._deleted)
        finally:
            self._running = False
        return self._code

    exec_ = exec

    def exit(self, code=0):
        # An exit before exec() is lost, as in Qt.
        if self._running:
            self._code = int(code)
            self._exit = True

    def quit(self):
        self.exit(0)

    def isRunning(self):
        return self._running

    def processEvents(self, flags=None, maxtime=None):
        _process_pending()
        return True

    def wakeUp(self):
        pass


# Easing curves

def _in_quad(t):
    return t * t


def _out_quad(t):
    return -t * (t - 2)


def _in_out_quad(t):
    t *= 2
    if t < 1:
        return t * t / 2
    t -= 1
    return -0.5 * (t * (t - 2) - 1)


def _in_cubic(t):
    return t * t * t


def _out_cubic(t):
    t -= 1
    return t * t * t + 1


def _in_out_cubic(t):
    t *= 2
    if t < 1:
        return 0.5 * t * t * t
    t -= 2
    return 0.5 * (t * t * t + 2)


def _in_quart(t):
    return t * t * t * t


def _out_quart(t):
    t -= 1
    return -(t * t * t * t - 1)


def _in_out_quart(t):
    t *= 2
    if t < 1:
        return 0.5 * t * t * t * t
    t -= 2
    return -0.5 * (t * t * t * t - 2)


def _in_quint(t):
    return t * t * t * t * t


def _out_quint(t):
    t -= 1
    return t * t * t * t * t + 1


def _in_out_quint(t):
    t *= 2
    if t < 1:
        return 0.5 * t * t * t * t * t
    t -= 2
    return 0.5 * (t * t * t * t * t + 2)


def _in_sine(t):
    return 1.0 if t == 1.0 else -math.cos(t * math.pi / 2) + 1.0


def _out_sine(t):
    return math.sin(t * math.pi / 2)


def _in_out_sine(t):
    return -0.5 * (math.cos(math.pi * t) - 1)


def _in_expo(t):
    return t if t in (0.0, 1.0) else 2.0 ** (10 * (t - 1)) - 0.001


def _out_expo(t):
    return 1.0 if t == 1.0 else 1.001 * (-(2.0 ** (-10 * t)) + 1)


def _in_out_expo(t):
    if t == 0.0:
        return 0.0
    if t == 1.0:
        return 1.0
    t *= 2.0
    if t < 1:
        return 0.5 * 2.0 ** (10 * (t - 1)) - 0.0005
    return 0.5 * 1.0005 * (-(2.0 ** (-10 * (t - 1))) + 2)


def _in_circ(t):
    return -(math.sqrt(1 - t * t) - 1)


def _out_circ(t):
    t -= 1.0
    return math.sqrt(1 - t * t)


def _in_out_circ(t):
    t *= 2.0
    if t < 1:
        return -0.5 * (math.sqrt(1 - t * t) - 1)
    t -= 2.0
    return 0.5 * (math.sqrt(1 - t * t) + 1)


def _in_back(t, s):
    return t * t * ((s + 1) * t - s)


def _out_back(t, s):
    t -= 1.0
    return t * t * ((s + 1) * t + s) + 1


def _in_out_back(t, s):
    t *= 2.0
    if t < 1:
        s *= 1.525
        return 0.5 * (t * t * ((s + 1) * t - s))
    t -= 2
    s *= 1.525
    return 0.5 * (t * t * ((s + 1) * t + s) + 2)


def _in_elastic_helper(t, b, c, d, a, p):
    if t == 0:
        return b
    t_adj = t / d
    if t_adj == 1:
        return b + c
    if p < 0:
        p = d * 0.3
    if a < 0 or a < abs(c):
        a = c
        s = p / 4.0
    else:
        s = p / (2 * math.pi) * math.asin(c / a)
    t_adj -= 1.0
    return -(a * 2.0 ** (10 * t_adj) * math.sin((t_adj * d - s) * (2 * math.pi) / p)) + b


def _out_elastic_helper(t, b, c, d, a, p):
    if t == 0:
        return 0
    if t >= 1:
        return c
    if p < 0:
        p = 0.3
    if a < c:
        a = c
        s = p / 4.0
    else:
        s = p / (2 * math.pi) * math.asin(c / a)
    return a * 2.0 ** (-10 * t) * math.sin((t - s) * (2 * math.pi) / p) + c


def _in_out_elastic(t, a, p):
    if t == 0:
        return 0.0
    t *= 2.0
    if t == 2:
        return 1.0
    if p < 0:
        p = 0.3 * 1.5
    if a < 1.0:
        a = 1.0
        s = p / 4.0
    else:
        s = p / (2 * math.pi) * math.asin(1.0 / a)
    if t < 1:
        return -0.5 * (a * 2.0 ** (10 * (t - 1)) * math.sin((t - 1 - s) * (2 * math.pi) / p))
    return a * 2.0 ** (-10 * (t - 1)) * math.sin((t - 1 - s) * (2 * math.pi) / p) * 0.5 + 1.0


def _out_bounce_helper(t, c, a):
    if t == 1.0:
        return c
    if t < 4 / 11.0:
        return c * (7.5625 * t * t)
    if t < 8 / 11.0:
        t -= 6 / 11.0
        return -a * (1.0 - (7.5625 * t * t + 0.75)) + c
    if t < 10 / 11.0:
        t -= 9 / 11.0
        return -a * (1.0 - (7.5625 * t * t + 0.9375)) + c
    t -= 21 / 22.0
    return -a * (1.0 - (7.5625 * t * t + 0.984375)) + c


def _in_bounce(t, a):
    return 1.0 - _out_bounce_helper(1.0 - t, 1.0, a)


def _in_out_bounce(t, a):
    if t < 0.5:
        return _in_bounce(2 * t, a) / 2
    return 1.0 if t == 1.0 else _out_bounce_helper(2 * t - 1, 1.0, a) / 2 + 0.5


def _out_in(out, into):
    def curve(t):
        if t < 0.5:
            return out(2 * t) / 2
        return into(2 * t - 1) / 2 + 0.5
    return curve


# type number -> function of the progress (and the curve for the ones with parameters)
_EASING = {
    1: _in_quad, 2: _out_quad, 3: _in_out_quad, 4: _out_in(_out_quad, _in_quad),
    5: _in_cubic, 6: _out_cubic, 7: _in_out_cubic, 8: _out_in(_out_cubic, _in_cubic),
    9: _in_quart, 10: _out_quart, 11: _in_out_quart, 12: _out_in(_out_quart, _in_quart),
    13: _in_quint, 14: _out_quint, 15: _in_out_quint, 16: _out_in(_out_quint, _in_quint),
    17: _in_sine, 18: _out_sine, 19: _in_out_sine, 20: _out_in(_out_sine, _in_sine),
    21: _in_expo, 22: _out_expo, 23: _in_out_expo, 24: _out_in(_out_expo, _in_expo),
    25: _in_circ, 26: _out_circ, 27: _in_out_circ, 28: _out_in(_out_circ, _in_circ),
    43: lambda t: (math.sin(t * math.pi * 2 - math.pi / 2) + 1) / 2,
    44: lambda t: (math.cos(t * math.pi * 2 - math.pi / 2) + 1) / 2,
}


class QEasingCurve(QtBase):
    def __init__(self, kind=0):
        if isinstance(kind, QEasingCurve):
            self._type = kind._type
            self._amplitude, self._period, self._overshoot = kind._amplitude, kind._period, kind._overshoot
            self._bezier = list(kind._bezier)
            self._custom = kind._custom
            return
        self._type = int(kind)
        self._amplitude = 1.0
        self._period = 0.3
        self._overshoot = 1.70158
        self._bezier = []
        self._custom = None

    def type(self):
        return QEasingCurve.Type(self._type)

    def setType(self, kind):
        self._type = int(kind)
        self._bezier = []

    def amplitude(self):
        return self._amplitude

    def setAmplitude(self, value):
        self._amplitude = float(value)

    def period(self):
        return self._period

    def setPeriod(self, value):
        self._period = float(value)

    def overshoot(self):
        return self._overshoot

    def setOvershoot(self, value):
        self._overshoot = float(value)

    def addCubicBezierSegment(self, c1, c2, end_point):
        self._bezier.append((c1, c2, end_point))

    def toCubicSpline(self):
        points = []
        for c1, c2, end in self._bezier:
            points.extend((c1, c2, end))
        return points

    def setCustomType(self, func):
        self._custom = func
        self._type = int(QEasingCurve.Custom)

    def customType(self):
        return self._custom

    def __eq__(self, other):
        return isinstance(other, QEasingCurve) and (self._type, self._amplitude, self._period, self._overshoot) == (
            other._type, other._amplitude, other._period, other._overshoot) and self.toCubicSpline() == other.toCubicSpline()

    def __hash__(self):
        return hash(self._type)

    def valueForProgress(self, progress):
        progress = min(1.0, max(0.0, float(progress)))
        kind = self._type
        if kind == 0:
            return progress
        func = _EASING.get(kind)
        if func is not None:
            return func(progress)
        if 33 <= kind <= 36:
            s = self._overshoot
            if kind == 33:
                return _in_back(progress, s)
            if kind == 34:
                return _out_back(progress, s)
            if kind == 35:
                return _in_out_back(progress, s)
            return (_out_back(progress * 2, s) / 2 if progress < 0.5 else _in_back(2 * progress - 1, s) / 2 + 0.5)
        if 29 <= kind <= 32:
            a, p = self._amplitude, self._period
            if kind == 29:
                return _in_elastic_helper(progress, 0, 1, 1, a, p)
            if kind == 30:
                return _out_elastic_helper(progress, 0, 1, 1, a, p)
            if kind == 31:
                return _in_out_elastic(progress, a, p)
            if progress < 0.5:
                return _out_elastic_helper(progress * 2, 0, 0.5, 1.0, a, p)
            return 0.5 + _in_elastic_helper(2 * progress - 1.0, 0.0, 0.5, 1.0, a, p)
        if 37 <= kind <= 40:
            a = self._amplitude
            if kind == 37:
                return _in_bounce(progress, a)
            if kind == 38:
                return _out_bounce_helper(progress, 1, a)
            if kind == 39:
                return _in_out_bounce(progress, a)
            if progress < 0.5:
                return _out_bounce_helper(progress * 2, 0.5, a)
            return 1.0 - _out_bounce_helper(2.0 - 2 * progress, 0.5, a)
        if kind == 45:
            return self._bezier_value(progress)
        if kind == 47 and self._custom is not None:
            return self._custom(progress)
        return progress

    def _bezier_value(self, x):
        segments = self._bezier
        if not segments:
            return x
        last = segments[-1][2]
        if last.x() != 1.0 or last.y() != 1.0:
            return x
        start_x, start_y = 0.0, 0.0
        for c1, c2, end in segments:
            if end.x() >= x:
                break
            start_x, start_y = end.x(), end.y()
        else:
            return 1.0
        lo, hi = 0.0, 1.0
        t = 0.5
        for _ in range(60):
            t = (lo + hi) / 2
            u = 1 - t
            px = u * u * u * start_x + 3 * u * u * t * c1.x() + 3 * u * t * t * c2.x() + t * t * t * end.x()
            if px < x:
                lo = t
            else:
                hi = t
        u = 1 - t
        return u * u * u * start_y + 3 * u * u * t * c1.y() + 3 * u * t * t * c2.y() + t * t * t * end.y()


# Animations. One driver ticks every running animation at about 60 Hz on the clock of the GUI.

class _AnimationDriver:
    INTERVAL = 16

    def __init__(self):
        self.running = []
        self._handle = None
        self._scheduler = None
        self._last = 0.0

    def register(self, animation):
        if self._scheduler is not _scheduler:
            # The event loop was replaced (a test restarted the GUI); the old timer is gone.
            self.running = []
            self._handle = None
            self._scheduler = _scheduler
        if animation not in self.running:
            self.running.append(animation)
        if self._handle is None:
            self._last = now_ms()
            self._handle = _scheduler.set_timeout(_weakly(self._tick), self.INTERVAL)

    def unregister(self, animation):
        if animation in self.running:
            self.running.remove(animation)
        if not self.running and self._handle is not None and self._scheduler is _scheduler:
            _scheduler.clear_timeout(self._handle)
            self._handle = None

    def _tick(self):
        self._handle = None
        now = now_ms()
        delta = int(now - self._last)
        self._last += delta
        for animation in list(self.running):
            if animation in self.running and not animation._deleted:
                animation._advance(delta)
        if self.running and self._handle is None:
            self._handle = _scheduler.set_timeout(_weakly(self._tick), self.INTERVAL)


_animations = _AnimationDriver()

_STOPPED, _PAUSED, _RUNNING = 0, 1, 2


class QAbstractAnimation(QObject):
    finished = Signal()
    stateChanged = Signal(object, object)
    currentLoopChanged = Signal(int)
    directionChanged = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = _STOPPED
        self._direction = 0
        self._loop_count = 1
        self._current_loop = 0
        self._current_time = 0
        self._total_time = 0
        self._delete_when_stopped = False

    def duration(self):
        return 0

    def totalDuration(self):
        dura = self.duration()
        if dura <= 0:
            return dura
        return -1 if self._loop_count < 0 else dura * self._loop_count

    def state(self):
        return QAbstractAnimation.State(self._state)

    def direction(self):
        return QAbstractAnimation.Direction(self._direction)

    def setDirection(self, direction):
        direction = int(direction)
        if self._direction == direction:
            return
        if self._state == _STOPPED:
            if direction == 1:
                self._current_time = self.duration()
                self._current_loop = self._loop_count - 1
            else:
                self._current_time = 0
                self._current_loop = 0
        self._direction = direction
        self.updateDirection(QAbstractAnimation.Direction(direction))
        self.directionChanged.emit(QAbstractAnimation.Direction(direction))

    def loopCount(self):
        return self._loop_count

    def setLoopCount(self, count):
        self._loop_count = int(count)

    def currentLoop(self):
        return self._current_loop

    def currentTime(self):
        return self._total_time

    def currentLoopTime(self):
        return self._current_time

    def setCurrentTime(self, msecs):
        msecs = max(int(msecs), 0)
        dura = self.duration()
        total = dura if dura <= 0 else (-1 if self._loop_count < 0 else dura * self._loop_count)
        if total != -1:
            msecs = min(total, msecs)
        self._total_time = msecs
        old_loop = self._current_loop
        self._current_loop = 0 if dura <= 0 else msecs // dura
        if self._current_loop == self._loop_count:
            self._current_time = max(0, dura)
            self._current_loop = max(0, self._loop_count - 1)
        elif self._direction == 0:
            self._current_time = msecs if dura <= 0 else msecs % dura
        else:
            self._current_time = msecs if dura <= 0 else int(math.fmod(msecs - 1, dura)) + 1
            if self._current_time == dura:
                self._current_loop -= 1
        self.updateCurrentTime(self._current_time)
        if self._current_loop != old_loop:
            self.currentLoopChanged.emit(self._current_loop)
        if (self._direction == 0 and self._total_time == total) or (self._direction == 1 and self._total_time == 0):
            self.stop()

    def _advance(self, delta):
        if self._state == _RUNNING:
            self.setCurrentTime(self._total_time + (delta if self._direction == 0 else -delta))

    def start(self, policy=None):
        if self._state == _RUNNING:
            return
        self._delete_when_stopped = policy is not None and int(policy) == 1
        self._set_state(_RUNNING)

    def pause(self):
        if self._state != _STOPPED:
            self._set_state(_PAUSED)

    def resume(self):
        if self._state == _PAUSED:
            self._set_state(_RUNNING)

    def setPaused(self, paused):
        if paused:
            self.pause()
        else:
            self.resume()

    def stop(self):
        if self._state != _STOPPED:
            self._set_state(_STOPPED)

    def _set_state(self, new):
        if self._state == new or self._loop_count == 0:
            return
        old = self._state
        old_time, old_loop, old_direction = self._current_time, self._current_loop, self._direction
        if new in (_PAUSED, _RUNNING) and old == _STOPPED:
            self._total_time = self._current_time = 0 if self._direction == 0 else (
                self.duration() if self._loop_count == -1 else self.totalDuration())
        self._state = new
        if old == _RUNNING:
            _animations.unregister(self)
        if new == _RUNNING:
            _animations.register(self)
        self.updateState(QAbstractAnimation.State(new), QAbstractAnimation.State(old))
        if new != self._state:
            return
        self.stateChanged.emit(QAbstractAnimation.State(new), QAbstractAnimation.State(old))
        if new != self._state:
            return
        if new == _RUNNING:
            if old == _STOPPED:
                self.setCurrentTime(self._total_time)
        elif new == _STOPPED:
            dura = self.duration()
            if self._delete_when_stopped:
                self.deleteLater()
            if (dura == -1 or self._loop_count < 0
                    or (old_direction == 0 and old_time * (old_loop + 1) == dura * self._loop_count)
                    or (old_direction == 1 and old_time == 0)):
                self.finished.emit()

    def updateCurrentTime(self, current_time):
        pass

    def updateState(self, new_state, old_state):
        pass

    def updateDirection(self, direction):
        pass

    def _delete(self):
        _animations.unregister(self)
        super()._delete()


def _lerp(a, b, progress):
    return a + (b - a) * progress


def _qround(value):
    return int(math.floor(value + 0.5))


def _interpolate(start, end, progress):
    """Qt's interpolation of the types an animation of the application can carry."""
    kind = type(start).__name__
    if isinstance(start, bool) or isinstance(end, bool):
        return start if progress < 1 else end
    if isinstance(start, int) and isinstance(end, int):
        return int(_lerp(start, end, progress))
    if isinstance(start, (int, float)) and isinstance(end, (int, float)):
        return float(_lerp(start, end, progress))
    if kind in ("QPointF", "QPoint") and type(end).__name__ == kind:
        cast = _qround if kind == "QPoint" else float
        return type(start)(cast(_lerp(start.x(), end.x(), progress)), cast(_lerp(start.y(), end.y(), progress)))
    if kind in ("QSizeF", "QSize") and type(end).__name__ == kind:
        cast = _qround if kind == "QSize" else float
        return type(start)(cast(_lerp(start.width(), end.width(), progress)),
                           cast(_lerp(start.height(), end.height(), progress)))
    if kind == "QRect" and type(end).__name__ == kind:
        # Qt interpolates the edges.
        left, top = int(_lerp(start.left(), end.left(), progress)), int(_lerp(start.top(), end.top(), progress))
        right = int(_lerp(start.right(), end.right(), progress))
        bottom = int(_lerp(start.bottom(), end.bottom(), progress))
        return type(start)(left, top, right - left + 1, bottom - top + 1)
    if kind == "QRectF" and type(end).__name__ == kind:
        return type(start)(_lerp(start.x(), end.x(), progress), _lerp(start.y(), end.y(), progress),
                           _lerp(start.width(), end.width(), progress), _lerp(start.height(), end.height(), progress))
    if kind == "QColor" and type(end).__name__ == kind:
        return type(start)(*(int(_lerp(a, b, progress)) for a, b in zip(
            (start.red(), start.green(), start.blue(), start.alpha()),
            (end.red(), end.green(), end.blue(), end.alpha()))))
    return start if progress < 1 else end


class QVariantAnimation(QAbstractAnimation):
    valueChanged = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._duration = 250
        self._keys = []
        self._easing = QEasingCurve()
        self._value = None
        self._has_value = False

    def duration(self):
        return self._duration

    def setDuration(self, msecs):
        msecs = int(msecs)
        if msecs < 0 or self._duration == msecs:
            return
        self._duration = msecs
        self._update_value()

    def startValue(self):
        return self.keyValueAt(0)

    def setStartValue(self, value):
        self.setKeyValueAt(0, value)

    def endValue(self):
        return self.keyValueAt(1)

    def setEndValue(self, value):
        self.setKeyValueAt(1, value)

    def keyValueAt(self, step):
        for key, value in self._keys:
            if key == step:
                return value
        return None

    def setKeyValueAt(self, step, value):
        step = float(step)
        if step < 0.0 or step > 1.0:
            return
        for index, (key, _) in enumerate(self._keys):
            if key == step:
                self._keys[index] = (step, value)
                break
        else:
            self._keys.append((step, value))
            self._keys.sort(key=lambda item: item[0])
        self._update_value()

    def keyValues(self):
        return list(self._keys)

    def setKeyValues(self, values):
        self._keys = sorted(((float(k), v) for k, v in values), key=lambda item: item[0])
        self._update_value()

    def currentValue(self):
        return self._value

    def easingCurve(self):
        return self._easing

    def setEasingCurve(self, curve):
        self._easing = QEasingCurve(curve)
        self._update_value()

    def interpolated(self, start, end, progress):
        return _interpolate(start, end, progress)

    def updateCurrentValue(self, value):
        pass

    def updateCurrentTime(self, current_time):
        self._update_value()

    def _update_value(self):
        keys = self._keys
        if len(keys) < 2:
            return
        end_progress = 1.0 if self._direction == 0 else 0.0
        progress = self._easing.valueForProgress(end_progress if self._duration == 0
                                                 else self._current_time / self._duration)
        for index, (key, _) in enumerate(keys):
            if key >= progress:
                break
        else:
            index = len(keys)
        if index == 0:
            start, end = keys[0], keys[1]
        elif index == len(keys):
            start, end = keys[-2], keys[-1]
        else:
            start, end = keys[index - 1], keys[index]
        span = end[0] - start[0]
        local = (progress - start[0]) / span if span else 1.0
        value = self.interpolated(start[1], end[1], local)
        previous, self._value = self._value, value
        self.updateCurrentValue(value)
        if not self._has_value or previous != value:
            self._has_value = True
            self.valueChanged.emit(value)


# Processes. A browser starts none.

class _StartDetached:
    def __get__(self, obj, objtype=None):
        if obj is None:
            return lambda program, arguments=None, workingDirectory=None: (False, 0)
        return lambda: False


class QProcess(QObject):
    started = Signal()
    finished = Signal(int, object)
    errorOccurred = Signal(object)
    stateChanged = Signal(object)
    readyReadStandardOutput = Signal()
    readyReadStandardError = Signal()

    startDetached = _StartDetached()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._program = ""
        self._arguments = []
        self._directory = ""
        self._error = int(QProcess.UnknownError)
        self._error_text = ""

    def setProgram(self, program):
        self._program = str(program)

    def program(self):
        return self._program

    def setArguments(self, arguments):
        self._arguments = list(arguments)

    def arguments(self):
        return list(self._arguments)

    def setWorkingDirectory(self, directory):
        self._directory = str(directory)

    def workingDirectory(self):
        return self._directory

    def start(self, program=None, arguments=None, mode=None):
        if isinstance(program, str):
            self._program = program
            self._arguments = list(arguments or [])
        self._error = int(QProcess.FailedToStart)
        self._error_text = f"Process failed to start: {self._program}"
        self.errorOccurred.emit(QProcess.ProcessError(self._error))

    def state(self):
        return QProcess.ProcessState(0)

    def error(self):
        return QProcess.ProcessError(self._error)

    def errorString(self):
        return self._error_text

    def exitCode(self):
        return 0

    def exitStatus(self):
        return QProcess.ExitStatus(0)

    def processId(self):
        return 0

    def waitForStarted(self, msecs=30000):
        return False

    def waitForFinished(self, msecs=30000):
        return False

    def readAllStandardOutput(self):
        return QByteArray(b"")

    def readAllStandardError(self):
        return QByteArray(b"")

    def kill(self):
        pass

    terminate = kill

    @staticmethod
    def execute(program, arguments=None):
        return -2


# Item models

class QModelIndex(QtBase):
    def __init__(self, row=-1, column=-1, model=None, pointer=None):
        self._row, self._column, self._model, self._pointer = row, column, model, pointer

    def row(self):
        return self._row

    def column(self):
        return self._column

    def model(self):
        return self._model

    def isValid(self):
        return self._row >= 0 and self._column >= 0 and self._model is not None

    def internalPointer(self):
        return self._pointer

    def parent(self):
        return self._model.parent(self) if self.isValid() else QModelIndex()

    def child(self, row, column):
        return self._model.index(row, column, self) if self.isValid() else QModelIndex()

    def internalId(self):
        return id(self._pointer)

    def data(self, role=0):
        return self._model.data(self, role) if self.isValid() else None

    def flags(self):
        return self._model.flags(self) if self.isValid() else 0

    def sibling(self, row, column):
        return self._model.index(row, column, self.parent()) if self._model is not None else QModelIndex()

    def siblingAtRow(self, row):
        return self.sibling(row, self._column)

    def siblingAtColumn(self, column):
        return self.sibling(self._row, column)

    def __eq__(self, other):
        return (isinstance(other, QModelIndex) and self._row == other._row and self._column == other._column
                and self._model is other._model
                and (self._pointer is other._pointer
                     or (isinstance(self._pointer, int) and self._pointer == other._pointer)))

    def __hash__(self):
        pointer = self._pointer if isinstance(self._pointer, int) else id(self._pointer)
        return hash((self._row, self._column, id(self._model), pointer))

    def __repr__(self):
        return f"QModelIndex({self._row},{self._column})"


class QPersistentModelIndex(QtBase):
    """An index that the model keeps up to date when rows or columns are inserted or removed."""

    def __init__(self, index=None):
        if isinstance(index, QPersistentModelIndex):
            index = index._index
        self._index = QModelIndex(index.row(), index.column(), index.model(), index._pointer) \
            if index is not None and index.isValid() else QModelIndex()
        model = self._index.model()
        if model is not None and self._index.isValid():
            model._track_persistent(self)

    def row(self):
        return self._index.row()

    def column(self):
        return self._index.column()

    def model(self):
        return self._index.model() if self._index.isValid() else None

    def isValid(self):
        return self._index.isValid()

    def internalPointer(self):
        return self._index.internalPointer()

    def parent(self):
        return self._index.parent()

    def child(self, row, column):
        return self._index.child(row, column)

    def sibling(self, row, column):
        return self._index.sibling(row, column)

    def data(self, role=0):
        return self._index.data(role)

    def flags(self):
        return self._index.flags()

    def __eq__(self, other):
        if isinstance(other, QPersistentModelIndex):
            other = other._index
        return isinstance(other, QModelIndex) and self._index == other

    def __hash__(self):
        return hash(self._index)

    def __repr__(self):
        return f"QPersistentModelIndex({self.row()},{self.column()})"


class QAbstractItemModel(QObject):
    dataChanged = Signal(object, object, object)
    headerDataChanged = Signal(object, int, int)
    modelAboutToBeReset = Signal()
    modelReset = Signal()
    layoutAboutToBeChanged = Signal()
    layoutChanged = Signal()
    rowsInserted = Signal(object, int, int)
    rowsRemoved = Signal(object, int, int)
    rowsAboutToBeInserted = Signal(object, int, int)
    rowsAboutToBeRemoved = Signal(object, int, int)
    columnsInserted = Signal(object, int, int)
    columnsRemoved = Signal(object, int, int)
    columnsAboutToBeInserted = Signal(object, int, int)
    columnsAboutToBeRemoved = Signal(object, int, int)

    def index(self, row, column=0, parent=None):
        if row < 0 or column < 0:
            return QModelIndex()
        return QModelIndex(row, column, self)

    def createIndex(self, row, column, pointer=None):
        return QModelIndex(row, column, self, pointer)

    def parent(self, index=None):
        return QModelIndex() if isinstance(index, QModelIndex) else QObject.parent(self)

    def rowCount(self, parent=None):
        return 0

    def columnCount(self, parent=None):
        return 0

    def hasChildren(self, parent=None):
        parent = parent if parent is not None else QModelIndex()
        return self.rowCount(parent) > 0 and self.columnCount(parent) > 0

    def data(self, index, role=0):
        return None

    def setData(self, index, value, role=2):
        return False

    def headerData(self, section, orientation, role=0):
        return None

    def flags(self, index):
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable

    def hasIndex(self, row, column, parent=None):
        parent = parent if parent is not None else QModelIndex()
        return 0 <= row < self.rowCount(parent) and 0 <= column < self.columnCount(parent)

    # Persistent indexes

    def _track_persistent(self, persistent):
        self.__dict__.setdefault("_persistents", []).append(weakref.ref(persistent))

    def persistentIndexList(self):
        alive = [p for p in (ref() for ref in self.__dict__.get("_persistents", ())) if p is not None]
        self.__dict__["_persistents"] = [weakref.ref(p) for p in alive]
        return alive

    def changePersistentIndex(self, from_index, to_index):
        for persistent in self.persistentIndexList():
            if persistent._index == from_index:
                persistent._index = QModelIndex(to_index.row(), to_index.column(), to_index.model(),
                                                to_index._pointer) if to_index.isValid() else QModelIndex()

    def _move_persistents(self, parent, first, last, vertical, inserted):
        count = last - first + 1
        for persistent in self.persistentIndexList():
            index = persistent._index
            if not index.isValid() or index.parent() != parent:
                continue
            position = index.row() if vertical else index.column()
            if inserted:
                if position >= first:
                    position += count
            elif first <= position <= last:
                persistent._index = QModelIndex()
                continue
            elif position > last:
                position -= count
            row, column = (position, index.column()) if vertical else (index.row(), position)
            persistent._index = QModelIndex(row, column, self, index._pointer)

    def beginResetModel(self):
        self.modelAboutToBeReset.emit()

    def endResetModel(self):
        for persistent in self.persistentIndexList():
            persistent._index = QModelIndex()
        self.modelReset.emit()

    def beginInsertRows(self, parent, first, last):
        self._pending = (parent, first, last)
        self.rowsAboutToBeInserted.emit(parent, first, last)

    def endInsertRows(self):
        self._move_persistents(*self._pending, True, True)
        self.rowsInserted.emit(*self._pending)

    def beginRemoveRows(self, parent, first, last):
        self._pending = (parent, first, last)
        self.rowsAboutToBeRemoved.emit(parent, first, last)

    def endRemoveRows(self):
        self._move_persistents(*self._pending, True, False)
        self.rowsRemoved.emit(*self._pending)

    def beginInsertColumns(self, parent, first, last):
        self._pending = (parent, first, last)
        self.columnsAboutToBeInserted.emit(parent, first, last)

    def endInsertColumns(self):
        self._move_persistents(*self._pending, False, True)
        self.columnsInserted.emit(*self._pending)

    def beginRemoveColumns(self, parent, first, last):
        self._pending = (parent, first, last)
        self.columnsAboutToBeRemoved.emit(parent, first, last)

    def endRemoveColumns(self):
        self._move_persistents(*self._pending, False, False)
        self.columnsRemoved.emit(*self._pending)

    def sort(self, column, order=0):
        pass

    def mimeTypes(self):
        return []

    def supportedDropActions(self):
        return 0


class QAbstractTableModel(QAbstractItemModel):
    def index(self, row, column=0, parent=None):
        if row < 0 or column < 0 or not self.hasIndex(row, column, parent):
            return QModelIndex()
        return QModelIndex(row, column, self)

    def hasChildren(self, parent=None):
        return parent is None or not parent.isValid()


class QAbstractListModel(QAbstractItemModel):
    def index(self, row, column=0, parent=None):
        if row < 0 or column != 0 or not self.hasIndex(row, column, parent):
            return QModelIndex()
        return QModelIndex(row, column, self)

    def columnCount(self, parent=None):
        return 1

    def hasChildren(self, parent=None):
        return parent is None or not parent.isValid()


class QItemSelectionRange(QtBase):
    def __init__(self, top_left=None, bottom_right=None):
        if isinstance(top_left, QItemSelectionRange):
            other = top_left
            self._top, self._left, self._bottom, self._right = other._top, other._left, other._bottom, other._right
            self._model, self._parent = other._model, other._parent
            return
        tl = top_left if top_left is not None else QModelIndex()
        br = bottom_right if bottom_right is not None else tl
        self._top, self._left = tl.row(), tl.column()
        self._bottom, self._right = br.row(), br.column()
        self._model = tl.model()
        self._parent = tl.parent() if tl.isValid() else QModelIndex()
        if tl.isValid() and (br.model() is not self._model or br.parent() != self._parent):
            self._model = None

    @classmethod
    def of(cls, model, top, left, bottom, right):
        return cls(model.index(top, left), model.index(bottom, right))

    def top(self):
        return self._top

    def left(self):
        return self._left

    def bottom(self):
        return self._bottom

    def right(self):
        return self._right

    def width(self):
        return self._right - self._left + 1

    def height(self):
        return self._bottom - self._top + 1

    def model(self):
        return self._model

    def parent(self):
        return self._parent

    def topLeft(self):
        return self._model.index(self._top, self._left, self._parent) if self._model is not None else QModelIndex()

    def bottomRight(self):
        return self._model.index(self._bottom, self._right, self._parent) if self._model is not None \
            else QModelIndex()

    def contains(self, index, column=None, parent=None):
        if column is None:
            if not index.isValid() or index.model() is not self._model:
                return False
            row, col, parent = index.row(), index.column(), index.parent()
        else:
            row, col = index, column
            parent = parent if parent is not None else QModelIndex()
        if not (self._top <= row <= self._bottom and self._left <= col <= self._right and self.isValid()
                and parent == self._parent):
            return False
        return bool(int(self._model.flags(self._model.index(row, col, parent))) & int(Qt.ItemIsSelectable))

    def intersects(self, other):
        return (self._model is other._model and self._parent == other._parent
                and (self._left <= other._right and other._left <= self._right)
                and (self._top <= other._bottom and other._top <= self._bottom))

    def intersected(self, other):
        if not self.intersects(other):
            return QItemSelectionRange()
        result = QItemSelectionRange(self)
        result._top, result._bottom = max(self._top, other._top), min(self._bottom, other._bottom)
        result._left, result._right = max(self._left, other._left), min(self._right, other._right)
        return result

    def indexes(self):
        out = []
        model = self._model
        if model is None:
            return out
        for r in range(self._top, self._bottom + 1):
            for c in range(self._left, self._right + 1):
                index = model.index(r, c, self._parent)
                flags = int(model.flags(index))
                if flags & int(Qt.ItemIsSelectable) and flags & int(Qt.ItemIsEnabled):
                    out.append(index)
        return out

    def isValid(self):
        return (self._model is not None and self._top >= 0 and self._left >= 0 and self._top <= self._bottom
                and self._left <= self._right)

    def isEmpty(self):
        if not self.isValid():
            return True
        model = self._model
        for r in range(self._top, self._bottom + 1):
            for c in range(self._left, self._right + 1):
                flags = int(model.flags(model.index(r, c, self._parent)))
                if flags & int(Qt.ItemIsSelectable) and flags & int(Qt.ItemIsEnabled):
                    return False
        return True

    def __eq__(self, other):
        return (isinstance(other, QItemSelectionRange) and self._model is other._model
                and (self._top, self._left, self._bottom, self._right) ==
                (other._top, other._left, other._bottom, other._right) and self._parent == other._parent)

    def __hash__(self):
        return hash((id(self._model), self._top, self._left, self._bottom, self._right))

    def __repr__(self):
        return f"QItemSelectionRange(({self._top},{self._left})-({self._bottom},{self._right}))"


def _split_range(rng, other, result):
    """Append the parts of `rng` that `other` (inside `rng`) leaves free to `result`."""
    model, parent = rng._model, rng._parent
    top, left, bottom, right = rng._top, rng._left, rng._bottom, rng._right

    def add(t, l, b, r):
        result.append(QItemSelectionRange(model.index(t, l, parent), model.index(b, r, parent)))

    if other._top > top:
        add(top, left, other._top - 1, right)
        top = other._top
    if other._bottom < bottom:
        add(other._bottom + 1, left, bottom, right)
        bottom = other._bottom
    if other._left > left:
        add(top, left, bottom, other._left - 1)
        left = other._left
    if other._right < right:
        add(top, other._right + 1, bottom, right)


class QItemSelection(list):
    def __init__(self, top_left=None, bottom_right=None):
        super().__init__()
        if isinstance(top_left, (list, tuple)):
            self.extend(top_left)
        elif top_left is not None:
            self.select(top_left, bottom_right)

    def select(self, top_left, bottom_right):
        if not top_left.isValid() or not bottom_right.isValid():
            return
        rng = QItemSelectionRange(top_left, bottom_right)
        if rng.isValid():
            self.append(rng)

    def indexes(self):
        return [index for rng in self for index in rng.indexes()]

    def contains(self, index):
        return any(r.contains(index) for r in self)

    def isEmpty(self):
        return not len(self)

    def merge(self, other, command=None):
        command = int(command) if command is not None else int(QItemSelectionModel.Select)
        select, deselect, toggle = (int(QItemSelectionModel.Select), int(QItemSelectionModel.Deselect),
                                    int(QItemSelectionModel.Toggle))
        if not len(other) or not command & (select | deselect | toggle):
            return
        new = [r for r in other if r.isValid()]
        intersections = []
        for rng in new:
            for old in self:
                if rng.intersects(old):
                    intersections.append(old.intersected(rng))
        for cut in intersections:
            t = 0
            while t < len(self):
                if self[t].intersects(cut):
                    _split_range(self[t], cut, self)
                    del self[t]
                else:
                    t += 1
            if command & toggle:
                n = 0
                while n < len(new):
                    if new[n].intersects(cut):
                        _split_range(new[n], cut, new)
                        del new[n]
                    else:
                        n += 1
        if not command & deselect:
            self.extend(new)

    @staticmethod
    def split(range_, other, result):
        _split_range(range_, other, result)


class QItemSelectionModel(QObject):
    selectionChanged = Signal(object, object)
    currentChanged = Signal(object, object)
    currentRowChanged = Signal(object, object)
    currentColumnChanged = Signal(object, object)
    modelChanged = Signal(object)

    def __init__(self, model=None, parent=None):
        super().__init__(parent)
        self._model = None
        self._ranges = QItemSelection()
        self._current_selection = QItemSelection()
        self._current_command = int(QItemSelectionModel.NoUpdate)
        self._current = QModelIndex()
        if model is not None:
            self.setModel(model)

    def model(self):
        return self._model

    def setModel(self, model):
        if model is self._model:
            return
        if self._model is not None:
            for name, slot in self._model_slots():
                getattr(self._model, name).disconnect(slot)
        self._model = model
        self.reset()
        if model is not None:
            for name, slot in self._model_slots():
                getattr(model, name).connect(slot)
        self.modelChanged.emit(model)

    def _model_slots(self):
        return (("rowsAboutToBeRemoved", self._rows_removed), ("rowsInserted", self._rows_inserted),
                ("columnsAboutToBeRemoved", self._columns_removed), ("columnsInserted", self._columns_inserted),
                ("modelReset", self.reset))

    # What the selection is

    def _finalize(self):
        self._ranges.merge(self._current_selection, self._current_command)
        self._current_selection = QItemSelection()

    def selection(self):
        selected = QItemSelection(self._ranges)
        selected.merge(self._current_selection, self._current_command)
        selected[:] = [r for r in selected if r.isValid()]
        return selected

    def hasSelection(self):
        if int(self._current_command) & (int(QItemSelectionModel.Toggle) | int(QItemSelectionModel.Deselect)):
            return len(self.selection()) > 0
        return bool(len(self._ranges) or len(self._current_selection))

    def selectedIndexes(self):
        return self.selection().indexes()

    def selectedRows(self, column=0):
        out = []
        seen = set()
        model = self._model
        for rng in self.selection():
            parent = rng.parent()
            for row in range(rng.top(), rng.bottom() + 1):
                key = (row, parent.row(), parent.column())
                if key in seen:
                    continue
                seen.add(key)
                if self.isRowSelected(row, parent):
                    out.append(model.index(row, column, parent))
        return out

    def selectedColumns(self, row=0):
        out = []
        seen = set()
        model = self._model
        for rng in self.selection():
            parent = rng.parent()
            for column in range(rng.left(), rng.right() + 1):
                key = (column, parent.row(), parent.column())
                if key in seen:
                    continue
                seen.add(key)
                if self.isColumnSelected(column, parent):
                    out.append(model.index(row, column, parent))
        return out

    def isSelected(self, index):
        if self._model is None or not self._ranges and not self._current_selection:
            return False
        if not index.isValid() or index.model() is not self._model:
            return False
        selected = any(r.contains(index) for r in reversed(self._ranges))
        if self._current_selection:
            command = self._current_command
            inside = any(r.contains(index) for r in self._current_selection)
            if command & int(QItemSelectionModel.Deselect) and selected:
                selected = not inside
            elif command & int(QItemSelectionModel.Toggle):
                selected ^= inside
            elif command & int(QItemSelectionModel.Select):
                selected |= inside
        if selected:
            flags = int(self._model.flags(index))
            return bool(flags & int(Qt.ItemIsSelectable))
        return False

    def _selectable(self, index):
        flags = int(self._model.flags(index))
        return bool(flags & int(Qt.ItemIsSelectable) and flags & int(Qt.ItemIsEnabled))

    def isRowSelected(self, row, parent=None):
        model = self._model
        parent = parent if parent is not None else QModelIndex()
        if model is None or (parent.isValid() and parent.model() is not model):
            return False
        if row < 0 or row >= model.rowCount(parent):
            return False
        columns = model.columnCount(parent)
        if columns == 0:
            return False
        if not self._ranges and not self._current_selection:
            return False
        for column in range(columns):
            index = model.index(row, column, parent)
            if not self._selectable(index):
                continue
            if not self.isSelected(index):
                return False
        return True

    def isColumnSelected(self, column, parent=None):
        model = self._model
        parent = parent if parent is not None else QModelIndex()
        if model is None or (parent.isValid() and parent.model() is not model):
            return False
        if column < 0 or column >= model.columnCount(parent):
            return False
        rows = model.rowCount(parent)
        if rows == 0:
            return False
        if not self._ranges and not self._current_selection:
            return False
        for row in range(rows):
            index = model.index(row, column, parent)
            if not self._selectable(index):
                continue
            if not self.isSelected(index):
                return False
        return True

    def rowIntersectsSelection(self, row, parent=None):
        model = self._model
        parent = parent if parent is not None else QModelIndex()
        if model is None or (parent.isValid() and parent.model() is not model):
            return False
        if not self._ranges and not self._current_selection:
            return False
        for rng in self.selection():
            if rng.parent() != parent or not rng.top() <= row <= rng.bottom():
                continue
            for column in range(rng.left(), rng.right() + 1):
                if self._selectable(model.index(row, column, parent)):
                    return True
        return False

    def columnIntersectsSelection(self, column, parent=None):
        model = self._model
        parent = parent if parent is not None else QModelIndex()
        if model is None or (parent.isValid() and parent.model() is not model):
            return False
        if not self._ranges and not self._current_selection:
            return False
        for rng in self.selection():
            if rng.parent() != parent or not rng.left() <= column <= rng.right():
                continue
            for row in range(rng.top(), rng.bottom() + 1):
                if self._selectable(model.index(row, column, parent)):
                    return True
        return False

    # Changing the selection

    def currentIndex(self):
        return self._current

    def _expand(self, selection, command):
        rows, columns = int(QItemSelectionModel.Rows), int(QItemSelectionModel.Columns)
        if not len(selection) and not command & (rows | columns):
            return selection
        expanded = QItemSelection()
        model = self._model
        for rng in selection:
            parent = rng.parent()
            if command & rows:
                count = model.columnCount(parent)
                expanded.append(QItemSelectionRange(model.index(rng.top(), 0, parent),
                                                    model.index(rng.bottom(), count - 1, parent)))
            elif command & columns:
                count = model.rowCount(parent)
                expanded.append(QItemSelectionRange(model.index(0, rng.left(), parent),
                                                    model.index(count - 1, rng.right(), parent)))
        return expanded

    def select(self, target, command=None):
        if self._model is None:
            return
        command = int(command) if command is not None else int(QItemSelectionModel.Select)
        if command == int(QItemSelectionModel.NoUpdate):
            return
        if isinstance(target, QModelIndex):
            selection = QItemSelection(target, target)
        else:
            selection = QItemSelection(target)
        old = QItemSelection(self._ranges)
        old.merge(self._current_selection, self._current_command)
        if command & (int(QItemSelectionModel.Rows) | int(QItemSelectionModel.Columns)):
            selection = self._expand(selection, command)
        if command & int(QItemSelectionModel.Clear):
            self._ranges = QItemSelection()
            self._current_selection = QItemSelection()
        if not command & int(QItemSelectionModel.Current):
            self._finalize()
        if command & (int(QItemSelectionModel.Toggle) | int(QItemSelectionModel.Select)
                      | int(QItemSelectionModel.Deselect)):
            self._current_command = command
            self._current_selection = selection
        new = QItemSelection(self._ranges)
        new.merge(self._current_selection, self._current_command)
        self._emit_selection_changed(new, old)

    def _emit_selection_changed(self, new, old):
        if (not len(old) and not len(new)) or list(old) == list(new):
            return
        if not len(old) or not len(new):
            self.selectionChanged.emit(new, old)
            return
        deselected = QItemSelection(old)
        selected = QItemSelection(new)
        i = 0
        while i < len(selected):
            for j, rng in enumerate(deselected):
                if selected[i] == rng:
                    del deselected[j]
                    del selected[i]
                    i -= 1
                    break
            i += 1
        intersections = []
        for old_rng in deselected:
            for new_rng in selected:
                if new_rng.intersects(old_rng):
                    intersections.append(new_rng.intersected(old_rng))
        for cut in intersections:
            for target in (deselected, selected):
                t = 0
                while t < len(target):
                    if target[t].intersects(cut):
                        _split_range(target[t], cut, target)
                        del target[t]
                    else:
                        t += 1
        if len(selected) or len(deselected):
            self.selectionChanged.emit(selected, deselected)

    def set_ranges(self, ranges):
        """Replace the selection with (top, left, bottom, right) ranges, as one change."""
        selection = QItemSelection()
        for top, left, bottom, right in ranges:
            selection.append(QItemSelectionRange.of(self._model, top, left, bottom, right))
        self.select(selection, QItemSelectionModel.ClearAndSelect)

    def setCurrentIndex(self, index, command=None):
        if self._model is None:
            return
        command = int(command) if command is not None else int(QItemSelectionModel.NoUpdate)
        if index == self._current:
            if command != int(QItemSelectionModel.NoUpdate):
                self.select(index, command)
            return
        previous = self._current
        self._current = index
        if command != int(QItemSelectionModel.NoUpdate):
            self.select(index, command)
        self.currentChanged.emit(index, previous)
        if index.row() != previous.row() or index.parent() != previous.parent():
            self.currentRowChanged.emit(index, previous)
        if index.column() != previous.column() or index.parent() != previous.parent():
            self.currentColumnChanged.emit(index, previous)

    def clearSelection(self):
        if not self._ranges and not self._current_selection:
            return
        self.select(QItemSelection(), QItemSelectionModel.Clear)

    def clear(self):
        self.clearSelection()
        self.clearCurrentIndex()

    def clearCurrentIndex(self):
        if self._current.isValid():
            previous = self._current
            self._current = QModelIndex()
            self.currentChanged.emit(self._current, previous)
            self.currentRowChanged.emit(self._current, previous)
            self.currentColumnChanged.emit(self._current, previous)

    def reset(self):
        blocked = self.blockSignals(True)
        self.clear()
        self.blockSignals(blocked)

    # Following the model

    def _shift(self, removed_first, removed_last, vertical):
        """Update the ranges for rows (or columns) removed from the root."""
        self._finalize()
        count = removed_last - removed_first + 1
        result = []
        for rng in self._ranges:
            first, last = (rng.top(), rng.bottom()) if vertical else (rng.left(), rng.right())
            if rng.parent().isValid() or last < removed_first:
                result.append(rng)
            elif first > removed_last:
                result.append(self._resized(rng, first - count, last - count, vertical))
            else:
                remaining = (last - first + 1) - (min(last, removed_last) - max(first, removed_first) + 1)
                if remaining > 0:
                    start = min(first, removed_first)
                    result.append(self._resized(rng, start, start + remaining - 1, vertical))
        self._ranges = QItemSelection(result)

    @staticmethod
    def _resized(rng, first, last, vertical):
        out = QItemSelectionRange(rng)
        if vertical:
            out._top, out._bottom = first, last
        else:
            out._left, out._right = first, last
        return out

    def _removal(self, parent, first, last, vertical):
        if parent.isValid() or self._model is None:
            return
        old = self.selection()
        count = last - first + 1
        self._shift(first, last, vertical)
        current = self._current
        if current.isValid():
            position = current.row() if vertical else current.column()
            if first <= position <= last:
                total = self._model.rowCount() if vertical else self._model.columnCount()
                target = first - 1 if first > 0 else (last + 1 - count if last + 1 < total else -1)
                if target < 0:
                    new = QModelIndex()
                elif vertical:
                    new = self._model.index(target, current.column())
                else:
                    new = self._model.index(current.row(), target)
                self._current = new
            elif position > last:
                self._current = (self._model.index(current.row() - count, current.column()) if vertical
                                 else self._model.index(current.row(), current.column() - count))
        self._emit_selection_changed(self.selection(), old)

    def _rows_removed(self, parent, first, last):
        self._removal(parent, first, last, True)

    def _columns_removed(self, parent, first, last):
        self._removal(parent, first, last, False)

    def _insertion(self, parent, first, last, vertical):
        if parent.isValid() or self._model is None:
            return
        count = last - first + 1
        self._finalize()
        result = []
        for rng in self._ranges:
            lo, hi = (rng.top(), rng.bottom()) if vertical else (rng.left(), rng.right())
            if rng.parent().isValid() or hi < first:
                result.append(rng)
            elif lo >= first:
                result.append(self._resized(rng, lo + count, hi + count, vertical))
            else:
                result.append(self._resized(rng, lo, first - 1, vertical))
                result.append(self._resized(rng, last + 1, hi + count, vertical))
        self._ranges = QItemSelection(result)
        current = self._current
        if current.isValid():
            position = current.row() if vertical else current.column()
            if position >= first:
                self._current = (self._model.index(current.row() + count, current.column()) if vertical
                                 else self._model.index(current.row(), current.column() + count))

    def _rows_inserted(self, parent, first, last):
        self._insertion(parent, first, last, True)

    def _columns_inserted(self, parent, first, last):
        self._insertion(parent, first, last, False)


# Small value classes

class QMimeData(QObject):
    def __init__(self):
        super().__init__()
        self._data = {}
        self._text = None
        self._urls = []

    def setData(self, fmt, data):
        self._data[fmt] = bytes(data)

    def data(self, fmt):
        return QByteArray(self._data.get(fmt, b""))

    def hasFormat(self, fmt):
        return fmt in self._data

    def formats(self):
        return list(self._data)

    def setText(self, text):
        self._text = str(text)

    def text(self):
        return self._text or ""

    def hasText(self):
        return self._text is not None

    def setUrls(self, urls):
        self._urls = list(urls)

    def urls(self):
        return list(self._urls)

    def hasUrls(self):
        return bool(self._urls)

    def hasImage(self):
        return False


class QByteArray(bytes):
    def data(self):
        return bytes(self)

    def toStdString(self):
        return self.decode("utf-8", "replace")

    def size(self):
        return len(self)

    def isEmpty(self):
        return not self


class QUrl(QtBase):
    def __init__(self, url=""):
        self._url = str(url._url if isinstance(url, QUrl) else url)

    @staticmethod
    def fromLocalFile(path):
        return QUrl("file:///" + str(path).replace("\\", "/"))

    def toLocalFile(self):
        return self._url[8:] if self._url.startswith("file:///") else ""

    def toString(self, *args):
        return self._url

    url = toString

    def isLocalFile(self):
        return self._url.startswith("file:")

    def isValid(self):
        return bool(self._url)

    def scheme(self):
        return self._url.split(":", 1)[0] if ":" in self._url else ""

    def __str__(self):
        return self._url

    def __eq__(self, other):
        return isinstance(other, QUrl) and other._url == self._url

    def __hash__(self):
        return hash(self._url)


class _SettingsStore:
    """The QSettings objects of the application share one dictionary. The host loads it at start and saves it
    on change. Settings made for a file of their own are apart from it, one dictionary per file name."""

    values = {}
    files = {}
    on_change = None


def settings_store():
    return _SettingsStore


class QSettings(QObject):
    def __init__(self, *args, **kwargs):
        super().__init__()
        self._group = []
        self._q_file = ""
        self._q_values = _SettingsStore.values
        if len(args) >= 2 and isinstance(args[0], str) and not isinstance(args[1], (str, QObject)):
            self._q_file = args[0]
            self._q_values = _SettingsStore.files.setdefault(args[0], {})

    def _key(self, key):
        return "/".join(self._group + [str(key)])

    def _q_changed(self):
        if not self._q_file and _SettingsStore.on_change is not None:
            _SettingsStore.on_change()

    def value(self, key, default=None, type=None):
        value = self._q_values.get(self._key(key), default)
        if type is not None and value is not None:
            try:
                if type is bool:
                    return value if isinstance(value, bool) else str(value).lower() in ("true", "1")
                return type(value)
            except (TypeError, ValueError):
                return default
        return value

    def setValue(self, key, value):
        self._q_values[self._key(key)] = value
        self._q_changed()

    def contains(self, key):
        return self._key(key) in self._q_values

    def remove(self, key):
        prefix = self._key(key)
        for k in [k for k in self._q_values if k == prefix or k.startswith(prefix + "/")]:
            del self._q_values[k]
        self._q_changed()

    def beginGroup(self, name):
        self._group.append(str(name))

    def endGroup(self):
        if self._group:
            self._group.pop()

    def allKeys(self):
        prefix = "/".join(self._group)
        return [k[len(prefix) + 1:] if prefix else k for k in self._q_values
                if not prefix or k.startswith(prefix + "/")]

    childKeys = allKeys

    def sync(self):
        pass

    def clear(self):
        self._q_values.clear()
        self._q_changed()

    def fileName(self):
        return self._q_file

    def status(self):
        return 0


class QStandardPaths(QtBase):
    # Every standard location is this one folder of the in-memory file system.
    _home = "/home/xyplane"

    @staticmethod
    def writableLocation(kind):
        return QStandardPaths._home

    @staticmethod
    def standardLocations(kind):
        return [QStandardPaths._home]


class QLocale(QtBase):
    def __init__(self, *args):
        pass

    @staticmethod
    def system():
        return QLocale()

    @staticmethod
    def c():
        return QLocale()

    def name(self):
        return "en_US"

    def decimalPoint(self):
        return "."

    def groupSeparator(self):
        return ","

    def toString(self, value, *args):
        return str(value)

    def toDouble(self, text):
        try:
            return float(text), True
        except ValueError:
            return 0.0, False

    def uiLanguages(self):
        return ["en-US"]

    @staticmethod
    def setDefault(locale):
        pass


class QCoreApplication(QObject):
    aboutToQuit = Signal()
    _app = None

    def __init__(self, argv=None):
        super().__init__()
        type(self)._set_instance(self)
        self._name = ""
        self._org = ""
        self._version = ""

    @classmethod
    def _set_instance(cls, app):
        QCoreApplication._app = app

    @staticmethod
    def instance():
        return QCoreApplication._app

    @staticmethod
    def processEvents(*args):
        _process_pending()

    @staticmethod
    def sendPostedEvents(*args):
        pass

    @staticmethod
    def postEvent(receiver, event, *args):
        _call_later_for(receiver, lambda: receiver.event(event), 0)

    @staticmethod
    def sendEvent(receiver, event):
        return bool(receiver.event(event))

    @staticmethod
    def setApplicationName(name):
        if QCoreApplication._app is not None:
            QCoreApplication._app._name = name

    @staticmethod
    def applicationName():
        return QCoreApplication._app._name if QCoreApplication._app is not None else ""

    @staticmethod
    def setOrganizationName(name):
        pass

    @staticmethod
    def setOrganizationDomain(name):
        pass

    @staticmethod
    def organizationName():
        return ""

    @staticmethod
    def setApplicationVersion(version):
        pass

    @staticmethod
    def applicationVersion():
        return ""

    @staticmethod
    def setAttribute(*args):
        pass

    @staticmethod
    def applicationDirPath():
        return "/"

    @staticmethod
    def applicationFilePath():
        return "/xyplane"

    @staticmethod
    def translate(context, text, *args):
        return text

    @staticmethod
    def quit():
        pass

    @staticmethod
    def exit(code=0):
        pass

    def exec(self):
        return 0

    @staticmethod
    def arguments():
        return ["xyplane"]


class QIODevice(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._buffer = bytearray()

    def open(self, mode=None):
        return True

    def close(self):
        pass

    def write(self, data):
        self._buffer += bytes(data)
        return len(data)

    def data(self):
        return QByteArray(bytes(self._buffer))

    def readAll(self):
        return self.data()

    def isOpen(self):
        return True


class QBuffer(QIODevice):
    def buffer(self):
        return self.data()

    def setData(self, data):
        self._buffer = bytearray(bytes(data))


class QFileInfo(QtBase):
    def __init__(self, path=""):
        self._path = Path(str(path))

    def fileName(self):
        return self._path.name

    def baseName(self):
        return self._path.name.split(".")[0]

    def completeBaseName(self):
        return self._path.stem

    def suffix(self):
        return self._path.suffix.lstrip(".")

    def absoluteFilePath(self):
        return str(self._path)

    filePath = absoluteFilePath

    def absolutePath(self):
        return str(self._path.parent)

    path = absolutePath

    def exists(self):
        return self._path.exists()

    def isFile(self):
        return self._path.is_file()

    def isDir(self):
        return self._path.is_dir()


def qVersion():
    return "6.12.1"


def QT_TRANSLATE_NOOP(context, text):
    return text


def qInstallMessageHandler(handler):
    return None


def qDebug(*args):
    pass


qWarning = qCritical = qInfo = qDebug

__all__ = [name for name in dir() if not name.startswith("_") and name not in (
    "inspect", "itertools", "json", "math", "time", "Path", "QtBase", "QtMeta")]
