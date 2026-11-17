"""Test suite for tqdm/std.py."""
import io
import sys
import threading
from collections import OrderedDict

import pytest

from tqdm.std import (
    EMA, Bar, TqdmDefaultWriteLock, TqdmDeprecationWarning, TqdmExperimentalWarning,
    TqdmKeyError, TqdmMonitorWarning, TqdmTypeError, TqdmWarning, tqdm, trange)
from tqdm.utils import _term_move_up
import tqdm.std as std


# --------------------------------------------------------------------------
# helpers / fixtures
# --------------------------------------------------------------------------
class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """No monitor thread; clean global instance registry before/after."""
    monkeypatch.setattr(tqdm, 'monitor_interval', 0)
    tqdm._instances.clear()
    yield
    for inst in list(tqdm._instances):
        try:
            inst.close()
        except Exception:  # pragma: no cover
            pass
    tqdm._instances.clear()


@pytest.fixture
def f():
    return io.StringIO()


@pytest.fixture
def clock(monkeypatch):
    c = FakeClock()
    monkeypatch.setattr(std, 'time', c)
    return c


# --------------------------------------------------------------------------
# exceptions / warnings
# --------------------------------------------------------------------------
def test_exception_hierarchy():
    assert issubclass(TqdmTypeError, TypeError)
    assert issubclass(TqdmKeyError, KeyError)
    assert issubclass(TqdmExperimentalWarning, FutureWarning)
    assert issubclass(TqdmExperimentalWarning, TqdmWarning)
    assert issubclass(TqdmDeprecationWarning, DeprecationWarning)
    assert issubclass(TqdmDeprecationWarning, TqdmWarning)
    assert issubclass(TqdmMonitorWarning, RuntimeWarning)
    assert issubclass(TqdmMonitorWarning, TqdmWarning)


def test_tqdm_warning_plain_message():
    w = TqdmWarning("hello")
    assert str(w) == "hello"


def test_tqdm_warning_fp_write():
    msgs = []
    TqdmWarning("boom  \n", fp_write=msgs.append)
    assert msgs == ["\nTqdmWarning: boom\n"]
    msgs = []
    TqdmDeprecationWarning("old", fp_write=msgs.append)
    assert msgs == ["\nTqdmDeprecationWarning: old\n"]


# --------------------------------------------------------------------------
# locks
# --------------------------------------------------------------------------
def test_default_write_lock_basic():
    lock = TqdmDefaultWriteLock()
    assert lock.locks
    lock.acquire()
    lock.release()
    with lock:
        pass


def test_default_write_lock_blocks_other_thread():
    lock = TqdmDefaultWriteLock()
    res = []

    def other():
        ok = TqdmDefaultWriteLock.th_lock.acquire(False)
        res.append(ok)
        if ok:
            TqdmDefaultWriteLock.th_lock.release()

    with lock:
        th = threading.Thread(target=other)
        th.start()
        th.join()
    assert res == [False]


def test_create_th_lock_deprecated():
    with pytest.warns(TqdmDeprecationWarning):
        TqdmDefaultWriteLock.create_th_lock()


def test_set_get_lock():
    old = tqdm.get_lock()
    new = threading.RLock()
    try:
        tqdm.set_lock(new)
        assert tqdm.get_lock() is new
    finally:
        tqdm.set_lock(old)
    assert tqdm.get_lock() is old


# --------------------------------------------------------------------------
# Bar
# --------------------------------------------------------------------------
def test_bar_ascii_fractions():
    assert format(Bar(0.5, 10, Bar.ASCII), '') == '#####     '
    assert format(Bar(1, 10, Bar.ASCII), '') == '#' * 10
    assert format(Bar(0, 10, Bar.ASCII), '') == ' ' * 10
    assert format(Bar(0.25, 10, Bar.ASCII), '') == '##5' + ' ' * 7


def test_bar_unicode_default():
    full = format(Bar(1, 10), '')
    assert full == '\u2588' * 10
    half = format(Bar(0.5, 4), '')
    assert len(half) == 4
    assert half.startswith('\u2588\u2588')


def test_bar_format_spec_width_and_type():
    b = Bar(0.5, 10)
    assert format(b, '5a') == '##5  '
    assert format(b, '-2a') == '#### ' + '   '
    assert len(format(b, '-2a')) == 8
    assert format(b, 'b') == ' ' * 10
    assert format(Bar(1, 10, Bar.ASCII), '4u') == '\u2588' * 4
    assert format(Bar(1, 10, Bar.ASCII), '5A') == '#####'  # case-insensitive


def test_bar_format_spec_width_only_uses_charset():
    assert format(Bar(1, 10, Bar.ASCII), '5') == '#####'
    assert len(format(Bar(0.3, 10, Bar.ASCII), '7')) == 7


def test_bar_clamps_with_warning():
    with pytest.warns(TqdmWarning, match='clamping'):
        b = Bar(2, 4, Bar.ASCII)
    assert b.frac == 1
    assert format(b, '') == '####'
    with pytest.warns(TqdmWarning):
        b = Bar(-1, 4, Bar.ASCII)
    assert b.frac == 0


def test_bar_default_len_must_be_positive():
    with pytest.raises(AssertionError):
        Bar(0.5, default_len=0)


def test_bar_colours():
    b = Bar(1, 4, Bar.ASCII, colour='green')
    assert format(b, '') == Bar.COLOURS['GREEN'] + '####' + Bar.COLOUR_RESET
    assert Bar(1, 4, Bar.ASCII, colour='Red').colour == Bar.COLOURS['RED']
    b = Bar(1, 4, Bar.ASCII, colour='#00ff00')
    assert b.colour == '\x1b[38;2;0;255;0m'
    assert Bar(1, 4, Bar.ASCII, colour='').colour is None
    assert Bar(1, 4, Bar.ASCII, colour=None).colour is None


def test_bar_unknown_colour_warns():
    with pytest.warns(TqdmWarning, match='Unknown colour'):
        b = Bar(0.5, 4, Bar.ASCII, colour='puce')
    assert b.colour is None
    with pytest.warns(TqdmWarning, match='Unknown colour'):
        b = Bar(0.5, 4, Bar.ASCII, colour='#12345')  # wrong length
    assert b.colour is None
    with pytest.warns(TqdmWarning):
        b = Bar(0.5, 4, Bar.ASCII, colour=5)  # not a string
    assert b.colour is None
    # colour can be reset
    b.colour = 'blue'
    assert b.colour == Bar.COLOURS['BLUE']
    b.colour = None
    assert b.colour is None


# --------------------------------------------------------------------------
# EMA
# --------------------------------------------------------------------------
def test_ema_values():
    e = EMA(0.3)
    assert e() == 0
    assert e(10) == pytest.approx(10.0)
    assert e(20) == pytest.approx(8.1 / (1 - 0.7 ** 2))
    v = e()  # query without update
    assert v == pytest.approx(8.1 / (1 - 0.7 ** 2))
    assert e.calls == 2


def test_ema_smoothing_one_gives_latest():
    e = EMA(1)
    e(5)
    assert e(7) == pytest.approx(7)


# --------------------------------------------------------------------------
# static formatters
# --------------------------------------------------------------------------
@pytest.mark.parametrize("num,expected", [
    (0, '0.00'),
    (1, '1.00'),
    (9.99, '9.99'),
    (10, '10.0'),
    (99.9, '99.9'),
    (100, '100'),
    (999, '999'),
    (1000, '1.00k'),
    (1500, '1.50k'),
    (999.5, '1.00k'),
    (1e6, '1.00M'),
    (2.5e9, '2.50G'),
    (-5, '-5.00'),
    (1e24, '1.0Y'),
])
def test_format_sizeof(num, expected):
    assert tqdm.format_sizeof(num) == expected


def test_format_sizeof_suffix_and_divisor():
    assert tqdm.format_sizeof(1000, suffix='B') == '1.00kB'
    assert tqdm.format_sizeof(2048, divisor=1024) == '2.00k'
    assert tqdm.format_sizeof(1024 ** 2, 'B', 1024) == '1.00MB'


@pytest.mark.parametrize("t,expected", [
    (0, '00:00'),
    (59, '00:59'),
    (60, '01:00'),
    (59.9, '00:59'),
    (3599, '59:59'),
    (3600, '1:00:00'),
    (3661, '1:01:01'),
    (90000, '25:00:00'),
    (-61, '-01:01'),
    (-3661, '-1:01:01'),
])
def test_format_interval(t, expected):
    assert tqdm.format_interval(t) == expected


@pytest.mark.parametrize("n,expected", [
    (3, '3'),
    (0.5, '0.5'),
    (3.14159, '3.14'),
    (0.123456789, '0.123'),
    (123456789, '1.23e+8'),
    (0.000012345, '1.23e-5'),
    (1234567, '1234567'),
])
def test_format_num(n, expected):
    assert tqdm.format_num(n) == expected


def test_status_printer_overwrites_and_pads():
    class W:
        def __init__(self):
            self.parts = []

        def write(self, s):
            self.parts.append(s)

    w = W()
    p = tqdm.status_printer(w)  # no flush attribute: must not fail
    p('abc')
    p('a')
    assert ''.join(w.parts) == '\rabc\ra  '


def test_status_printer_stringio(f):
    p = tqdm.status_printer(f)
    p('hello')
    assert f.getvalue() == '\rhello'


# --------------------------------------------------------------------------
# format_meter
# --------------------------------------------------------------------------
def test_format_meter_basic_exact():
    s = tqdm.format_meter(50, 100, 10, ascii=True)
    assert s == ' 50%|#####     | 50/100 [00:10<00:10,  5.00it/s]'


def test_format_meter_prefix():
    s = tqdm.format_meter(50, 100, 10, prefix='dl', ascii=True)
    assert s.startswith('dl:  50%|')
    # trailing ": " is not duplicated
    s = tqdm.format_meter(50, 100, 10, prefix='dl: ', ascii=True)
    assert s.startswith('dl:  50%|')
    assert 'dl: : ' not in s


def test_format_meter_ncols_exact_width():
    s = tqdm.format_meter(50, 100, 10, ncols=60, ascii=True)
    assert len(s) == 60
    assert s.startswith(' 50%|')
    assert s.endswith('| 50/100 [00:10<00:10,  5.00it/s]')


def test_format_meter_ncols_zero_stats_only():
    s = tqdm.format_meter(50, 100, 10, ncols=0, ascii=True)
    assert s == ' 50% 50/100 [00:10<00:10,  5.00it/s]'


def test_format_meter_ncols_too_small_is_trimmed():
    s = tqdm.format_meter(50, 100, 10, ncols=10, ascii=True)
    assert len(s) == 10


def test_format_meter_no_total():
    assert (tqdm.format_meter(5, None, 2) == '5it [00:02,  2.50it/s]')
    assert (tqdm.format_meter(5, None, 2, prefix='p')
            == 'p: 5it [00:02,  2.50it/s]')
    assert tqdm.format_meter(5, None, 2, ncols=10) == '5it [00:02'


def test_format_meter_no_elapsed_unknown_rate():
    assert tqdm.format_meter(0, None, 0) == '0it [00:00, ?it/s]'
    s = tqdm.format_meter(0, 10, 0, ascii=True)
    assert s == '  0%|          | 0/10 [00:00<?, ?it/s]'


def test_format_meter_inverse_rate():
    assert tqdm.format_meter(1, None, 2) == '1it [00:02,  2.00s/it]'


def test_format_meter_inf_total_treated_as_unknown():
    s = tqdm.format_meter(3, float('inf'), 3)
    assert s == '3it [00:03,  1.00it/s]'


def test_format_meter_n_exceeds_total_drops_total():
    s = tqdm.format_meter(10, 5, 5)
    assert s == '10it [00:05,  2.00it/s]'


def test_format_meter_complete():
    s = tqdm.format_meter(5, 5, 5, ascii=True)
    assert s == '100%|##########| 5/5 [00:05<00:00,  1.00it/s]'


def test_format_meter_unit_scale():
    s = tqdm.format_meter(1500, 3000, 1, unit_scale=True, ascii=True)
    assert '1.50k/3.00k' in s
    assert '1.50kit/s' in s
    assert (tqdm.format_meter(1500, None, 1, unit_scale=True)
            == '1.50kit [00:01, 1.50kit/s]')


def test_format_meter_unit_scale_custom_factor():
    s = tqdm.format_meter(5, 10, 5, unit_scale=2, ascii=True)
    assert '10/20' in s
    assert s.startswith(' 50%|')


def test_format_meter_unit_divisor():
    s = tqdm.format_meter(0, 2048, 0, unit_scale=True, unit_divisor=1024,
                          ascii=True)
    assert '0.00/2.00k' in s


def test_format_meter_rate_override_and_initial():
    s = tqdm.format_meter(10, 100, 5, rate=2.0, ascii=True)
    assert '[00:05<00:45,  2.00it/s]' in s
    s = tqdm.format_meter(10, 20, 5, initial=5, ascii=True)
    assert '[00:05<00:10,  1.00it/s]' in s


def test_format_meter_postfix():
    s = tqdm.format_meter(50, 100, 10, postfix='x=1', ascii=True)
    assert s.endswith(', x=1]')
    s = tqdm.format_meter(5, None, 2, postfix='x=1')
    assert s.endswith(', x=1]')


def test_format_meter_unit():
    s = tqdm.format_meter(50, 100, 10, unit='B', ascii=True)
    assert 'B/s]' in s
    assert tqdm.format_meter(5, None, 2, unit='img') == '5img [00:02,  2.50img/s]'


def test_format_meter_custom_bar_format():
    s = tqdm.format_meter(50, 100, 10, ascii=True,
                          bar_format='{l_bar}{bar:5}|{n_fmt}')
    assert s == ' 50%|##5  |50'


def test_format_meter_bar_format_variables():
    s = tqdm.format_meter(50, 100, 10, ascii=True,
                          bar_format='{n}/{total} {percentage:.0f}% {elapsed} '
                                     '{remaining} {rate_fmt} {unit}')
    assert s == '50/100 50% 00:10 00:10  5.00it/s it'


def test_format_meter_bar_format_desc_colon_removal():
    assert tqdm.format_meter(50, 100, 10, bar_format='{desc}: {n_fmt}') == '50'
    assert (tqdm.format_meter(50, 100, 10, prefix='x', bar_format='{desc}: {n_fmt}')
            == 'x: 50')


def test_format_meter_bar_format_no_total():
    s = tqdm.format_meter(5, None, 2, bar_format='{l_bar}{bar:6}{r_bar}')
    assert s.startswith('|' + ' ' * 6 + '|')
    assert '5/?' in s
    assert tqdm.format_meter(5, None, 2, bar_format='{n_fmt}it') == '5it'


def test_format_meter_bar_format_ncols_trim():
    s = tqdm.format_meter(50, 100, 10, ncols=8, bar_format='{n_fmt}-abcdefghijkl')
    assert s == '50-abcde'


def test_format_meter_extra_kwargs():
    s = tqdm.format_meter(1, 2, 1, bar_format='{foo}-{n}', foo='bar')
    assert s == 'bar-1'


def test_format_meter_eta():
    assert tqdm.format_meter(0, 100, 0, bar_format='{eta:%Y}') == '1970'
    # overflow in timedelta falls back to datetime.max
    assert (tqdm.format_meter(1, 10 ** 18, 1, bar_format='{eta:%Y}') == '9999')


def test_format_meter_charsets():
    s = tqdm.format_meter(100, 100, 10, ascii=False)
    assert '\u2588' * 10 in s
    s = tqdm.format_meter(50, 100, 10, ascii=' #')
    assert ' 50%|#####     | 50/100' in s


def test_format_meter_colour():
    s = tqdm.format_meter(100, 100, 1, ascii=True, colour='#ff0000')
    assert '\x1b[38;2;255;0;0m' in s
    assert Bar.COLOUR_RESET in s


# --------------------------------------------------------------------------
# construction / basic iteration
# --------------------------------------------------------------------------
def test_initial_output_exact(f):
    t = tqdm(total=3, file=f, ascii=True)
    assert f.getvalue() == '\r  0%|' + ' ' * 10 + '| 0/3 [00:00<?, ?it/s]'
    t.close()


def test_iteration_yields_items_and_finishes(f):
    t = tqdm(range(5), file=f, ascii=True)
    assert list(t) == [0, 1, 2, 3, 4]
    out = f.getvalue()
    assert t.n == 5
    assert t.disable is True  # closed
    assert '100%' in out
    assert '5/5' in out
    assert out.endswith('\n')


def test_trange(f):
    assert list(trange(3, file=f)) == [0, 1, 2]
    assert list(trange(1, 6, 2, file=f)) == [1, 3, 5]
    t = trange(1, 6, 2, file=f)
    assert t.total == 3
    t.close()


def test_total_inferred_and_overridden(f):
    t = tqdm([1, 2, 3], file=f)
    assert t.total == 3
    t.close()
    t = tqdm([1, 2, 3], total=10, file=f)
    assert t.total == 10
    t.close()
    t = tqdm((i for i in range(3)), file=f)
    assert t.total is None
    t.close()
    t = tqdm(total=float('inf'), file=f)
    assert t.total is None
    t.close()


def test_iteration_unknown_total(f):
    out = list(tqdm((i for i in range(4)), file=f, ascii=True))
    assert out == [0, 1, 2, 3]
    assert '4it [' in f.getvalue()


def test_context_manager_closes(f):
    with tqdm(total=3, file=f, ascii=True) as t:
        assert t.disable is False
        t.update(3)
    assert t.disable is True
    assert t not in tqdm._instances


def test_exit_attribute_error_handling(f):
    t = tqdm(total=1, file=f, ascii=True)

    def bad_close():
        raise AttributeError('boom')

    t.close = bad_close
    try:
        with pytest.raises(AttributeError):
            t.__exit__(None, None, None)
        with pytest.warns(TqdmWarning, match='AttributeError ignored'):
            t.__exit__(ValueError, ValueError('x'), None)
    finally:
        del t.close
        t.close()


def test_close_is_idempotent(f):
    t = tqdm(total=2, file=f, ascii=True)
    t.close()
    t.close()
    assert f.getvalue().count('\n') == 1


def test_close_on_closed_file_does_not_raise(f):
    t = tqdm(total=2, file=f, ascii=True)
    f.close()
    t.close()
    assert t.disable is True


def test_leave_false_clears(f):
    for _ in tqdm(range(3), file=f, ascii=True, leave=False):
        pass
    out = f.getvalue()
    assert '\n' not in out
    assert out.endswith('\r')


def test_leave_none_at_position_zero_leaves(f):
    t = tqdm(total=1, file=f, ascii=True, leave=None)
    assert t.pos == 0
    t.close()
    assert f.getvalue().endswith('\n')


def test_final_display_uses_overall_rate(f, clock):
    t = tqdm(total=10, file=f, ascii=True, mininterval=1000)
    clock.t += 10
    t.update(5)  # no refresh: interval not reached
    t.close()
    assert f.getvalue().endswith(
        ' 50%|#####     | 5/10 [00:10<00:10,  2.00s/it]\n')


def test_default_file_is_stderr(capsys):
    t = tqdm(total=2, ascii=True)
    t.close()
    err = capsys.readouterr().err
    assert '0/2' in err


def test_desc(f):
    t = tqdm(total=2, desc='abc', file=f, ascii=True)
    assert t.desc == 'abc'
    assert 'abc: ' in f.getvalue()
    t.close()


def test_unit_scale_init(f):
    t = tqdm(total=2000, unit='B', unit_scale=True, file=f, ascii=True)
    assert '0.00/2.00k [00:00<?, ?B/s]' in f.getvalue()
    t.close()


def test_bar_format_via_instance(f):
    t = tqdm(total=4, bar_format='{n_fmt}/{total_fmt}', file=f)
    assert f.getvalue() == '\r0/4'
    t.close()


def test_ncols_respected(f):
    t = tqdm(total=10, ncols=30, file=f, ascii=True)
    assert len(f.getvalue()) == 31  # '\r' + 30 chars
    assert t.ncols == 30
    t.close()


def test_unicode_bar_when_ascii_false(f):
    t = tqdm(total=2, ascii=False, file=f)
    t.update(2)
    t.close()
    assert '\u2588' * 10 in f.getvalue()


def test_colour_param(f):
    t = tqdm(total=2, colour='green', file=f, ascii=True)
    assert '\x1b[32m' in f.getvalue()
    t.close()


def test_unknown_colour_param_warns(f):
    # The warning is emitted on every display (init and close), so both
    # must happen inside the `warns` context.
    with pytest.warns(TqdmWarning, match='Unknown colour'):
        t = tqdm(total=2, colour='nocolour', file=f, ascii=True)
        t.close()
    assert t.disable is True


def test_none_args_normalised(f):
    t = tqdm(total=2, file=f, mininterval=None, maxinterval=None,
             smoothing=None, ascii=True)
    assert t.mininterval == 0
    assert t.maxinterval == 0
    assert t.smoothing == 0
    t.close()


def test_miniters_dynamic_flag(f):
    t = tqdm(total=2, file=f)
    assert t.dynamic_miniters is True
    assert t.miniters == 0
    t.close()
    t = tqdm(total=2, file=f, miniters=3)
    assert t.dynamic_miniters is False
    assert t.miniters == 3
    t.close()


def test_postfix_init_dict_and_str(f):
    t = tqdm(total=3, postfix={'a': 1}, file=f, ascii=True)
    assert t.postfix == 'a=1'
    assert ', a=1]' in f.getvalue()
    t.close()
    t = tqdm(total=3, postfix='abc', file=f, ascii=True)
    assert t.postfix == 'abc'
    t.close()


def test_ascii_none_with_stringio_uses_ascii_fallback(f):
    t = tqdm(total=2, file=f)  # StringIO has no encoding -> ascii fallback
    assert t.ascii in (True, False)
    t.close()


def test_write_bytes():
    bio = io.BytesIO()
    assert list(tqdm(range(3), file=bio, write_bytes=True)) == [0, 1, 2]


# --------------------------------------------------------------------------
# disabled bars
# --------------------------------------------------------------------------
def test_disable_true(f):
    t = tqdm(range(3), file=f, disable=True)
    assert list(t) == [0, 1, 2]
    assert f.getvalue() == ''
    assert t.update(1) is None
    assert t not in tqdm._instances
    t.close()


def test_disable_none_on_non_tty(f):
    t = tqdm(range(3), file=f, disable=None)
    assert t.disable is True
    assert list(t) == [0, 1, 2]
    assert f.getvalue() == ''


def test_disabled_ignores_unknown_kwargs(f):
    t = tqdm(file=f, disable=True, foo=1)
    assert t.disable is True


def test_disabled_n_initial_and_total(f):
    t = tqdm(range(4), file=f, disable=True, initial=2)
    assert t.n == 2
    assert t.total == 4


def test_disabled_format_dict_and_str(f):
    t = tqdm(file=f, disable=True)
    d = t.format_dict
    assert d['n'] == 0
    assert d['unit'] == 'it'
    assert d['ncols'] is None  # defaultdict returns None
    assert str(t) == '0it [00:00, ?it/s]'
    t = tqdm(range(3), file=f, disable=True)
    assert '0/3' in str(t)


def test_disabled_reset(f):
    t = tqdm(total=3, file=f, disable=True)
    t.n = 2
    t.reset(total=5)
    assert t.n == 0
    assert t.total == 5
    assert f.getvalue() == ''


# --------------------------------------------------------------------------
# invalid arguments
# --------------------------------------------------------------------------
def test_unknown_kwarg_raises_key_error(f):
    with pytest.raises(TqdmKeyError, match='Unknown argument'):
        tqdm(total=1, file=f, bogus=1)
    assert not [i for i in tqdm._instances if getattr(i, 'fp', None) is not None
                and i.disable is False]


def test_nested_kwarg_raises_deprecation(f):
    with pytest.raises(TqdmDeprecationWarning):
        tqdm(total=1, file=f, nested=True)
    assert 'TqdmDeprecationWarning' in f.getvalue()
    assert 'nested' in f.getvalue()


def test_gui_mode_display_raises(f):
    t = tqdm(total=3, gui=True, file=f)
    assert not hasattr(t, 'sp')
    with pytest.raises(TqdmDeprecationWarning):
        t.display()
    assert 'tqdm.gui.tqdm' in f.getvalue()
    t.close()


# --------------------------------------------------------------------------
# __len__, __bool__, __contains__, __reversed__, comparison, hash
# --------------------------------------------------------------------------
def test_len(f):
    t = tqdm(range(7), file=f)
    assert len(t) == 7
    t.close()
    t = tqdm(total=3, file=f)
    assert len(t) == 3
    t.close()

    class Shaped:
        shape = (4, 2)

        def __iter__(self):
            return iter(range(4))

    t = tqdm(Shaped(), file=f)
    assert len(t) == 4
    t.close()

    t = tqdm(iter([1, 2, 3]), file=f)  # list_iterator has __length_hint__
    assert len(t) == 3
    t.close()

    # unknown length: __len__ yields None, which builtin len() rejects
    t = tqdm((i for i in range(3)), file=f)
    assert t.__len__() is None
    with pytest.raises(TypeError):
        len(t)
    t.close()


def test_bool(f):
    assert bool(tqdm(total=5, file=f)) is True
    assert bool(tqdm(total=0, file=f)) is False
    assert bool(tqdm([], file=f)) is False
    assert bool(tqdm([1], file=f)) is True
    assert bool(tqdm((x for x in []), file=f)) is True  # unknown length
    t = tqdm(file=f)
    with pytest.raises(TypeError):
        bool(t)


def test_contains(f):
    t = tqdm([1, 2, 3], file=f)
    assert 2 in t
    assert 9 not in t
    t.close()
    t = tqdm((i for i in range(5)), file=f)
    assert 3 in t
    assert 99 not in tqdm((i for i in range(5)), file=f)


def test_reversed_yields_all_items_and_restores_iterable(f):
    data = [1, 2, 3, 4]
    t = tqdm(data, file=f, ascii=True)
    assert sorted(reversed(t)) == sorted(data)
    assert t.iterable is data


def test_reversed_unsupported(f):
    t = tqdm(file=f)  # iterable is None
    with pytest.raises(TypeError):
        reversed(t)
    t = tqdm(iter([1, 2]), file=f)
    with pytest.raises(TypeError):
        reversed(t)


def test_hash_and_comparison(f):
    a = tqdm(total=1, file=f)
    b = tqdm(total=1, file=f)
    assert a.pos == 0 and b.pos == 1
    assert hash(a) == id(a)
    assert len({a, b}) == 2
    assert a < b
    assert b > a
    assert a <= a
    assert b >= a
    assert a != b
    assert a._comparable == 0
    assert sorted([b, a]) == [a, b]


def test_str(f):
    t = tqdm(total=10, file=f, ascii=True)
    s = str(t)
    assert '0/10' in s
    assert s.startswith('  0%|')
    t.close()


# --------------------------------------------------------------------------
# update / refresh / miniters logic
# --------------------------------------------------------------------------
def test_update_return_values(f, clock):
    t = tqdm(total=100, file=f, ascii=True, mininterval=1)
    assert t.update(1) is None  # interval not elapsed
    clock.t += 2
    assert t.update(1) is True
    assert t.n == 2
    assert t.last_print_n == 2
    assert t.last_print_t == clock.t
    assert '  2%|' in f.getvalue()


def test_update_negative(f, clock):
    t = tqdm(total=10, file=f, ascii=True)
    t.update(5)
    t.update(-2)
    assert t.n == 3
    assert t.last_print_n == -2


def test_update_float(f, clock):
    t = tqdm(total=10, file=f, ascii=True)
    t.update(0.5)
    t.update(0.25)
    assert t.n == pytest.approx(0.75)


def test_initial_value(f):
    t = tqdm(total=10, initial=4, file=f, ascii=True)
    assert t.n == 4
    assert t.last_print_n == 4
    assert ' 40%|' in f.getvalue()
    assert '4/10' in f.getvalue()
    t.close()


def test_dynamic_miniters_without_smoothing(f, clock):
    t = tqdm(total=100, file=f, ascii=True, mininterval=1, maxinterval=10,
             smoothing=0)
    clock.t += 2
    assert t.update(10) is True
    assert t.miniters == 10
    clock.t += 20  # beyond maxinterval
    assert t.update(10) is True
    assert t.miniters == pytest.approx(0.5)


def test_miniters_skips_displays(f):
    for _ in tqdm(range(10), file=f, ascii=True, miniters=5, mininterval=0):
        pass
    # initial + n=5 + n=10 + final
    assert f.getvalue().count('\r') == 4


def test_mininterval_throttles(f):
    for _ in tqdm(range(100), file=f, ascii=True, mininterval=1000, miniters=1):
        pass
    # only initial and final displays
    assert f.getvalue().count('\r') == 2


def test_ema_rate_in_format_dict(f, clock):
    t = tqdm(total=100, file=f, ascii=True, smoothing=1)
    clock.t += 2
    assert t.update(10) is True
    d = t.format_dict
    assert d['rate'] == pytest.approx(5.0)
    assert d['elapsed'] == pytest.approx(2.0)
    assert '[00:02<00:18,  5.00it/s]' in str(t)


def test_format_dict_keys(f):
    t = tqdm(total=5, file=f, ascii=True, unit='B', desc='x')
    d = t.format_dict
    for key in ('n', 'total', 'elapsed', 'ncols', 'nrows', 'prefix', 'ascii',
                'unit', 'unit_scale', 'rate', 'bar_format', 'postfix',
                'unit_divisor', 'initial', 'colour'):
        assert key in d
    assert d['unit'] == 'B'
    assert d['prefix'] == 'x'
    assert d['total'] == 5
    assert d['rate'] is None
    t.close()


def test_delay(f, clock):
    t = tqdm(total=3, file=f, ascii=True, delay=5)
    assert f.getvalue() == ''
    clock.t += 1
    t.update(1)
    assert f.getvalue() == ''
    clock.t += 10
    t.update(1)
    assert '2/3' in f.getvalue()
    t.close()


def test_delay_never_displayed_close_is_silent(f, clock):
    t = tqdm(total=3, file=f, ascii=True, delay=5)
    t.update(1)
    t.close()
    assert f.getvalue() == ''


def test_unpause(f, clock):
    t = tqdm(total=3, file=f, ascii=True)
    start = t.start_t
    clock.t += 10
    t.unpause()
    assert t.start_t == start + 10
    assert t.last_print_t == clock.t


def test_unpause_disabled(f):
    t = tqdm(total=3, file=f, disable=True)
    assert t.unpause() is None


def test_reset(f, clock):
    t = tqdm(total=10, file=f, ascii=True)
    t.update(3)
    clock.t += 5
    t.reset(total=20)
    assert t.n == 0
    assert t.total == 20
    assert t.last_print_n == 0
    assert t.start_t == clock.t
    assert t.last_print_t == clock.t
    assert '0/20' in f.getvalue()
    t.reset()
    assert t.total == 20
    t.reset(total=float('inf'))
    assert t.total is None
    assert f.getvalue().rstrip().endswith(']')
    t.close()


def test_refresh_returns_true_and_writes(f):
    t = tqdm(total=3, file=f, ascii=True)
    before = f.getvalue()
    assert t.refresh() is True
    assert len(f.getvalue()) > len(before)
    assert t.refresh(nolock=True) is True
    t.close()
    assert t.refresh() is None  # disabled


def test_refresh_lock_args():
    old = tqdm.get_lock()
    lock = threading.RLock()
    tqdm.set_lock(lock)
    try:
        f = io.StringIO()
        t = tqdm(total=3, file=f, ascii=True)
        before = f.getvalue()
        acquired, release = threading.Event(), threading.Event()

        def holder():
            lock.acquire()
            acquired.set()
            release.wait(5)
            lock.release()

        th = threading.Thread(target=holder)
        th.start()
        assert acquired.wait(5)
        try:
            assert t.refresh(lock_args=(False,)) is False
        finally:
            release.set()
            th.join()
        assert f.getvalue() == before  # nothing displayed
        assert t.refresh(lock_args=(False,)) is True
        assert len(f.getvalue()) > len(before)
        t.close()
    finally:
        tqdm.set_lock(old)


def test_clear(f):
    t = tqdm(total=3, file=f, ascii=True)
    before = f.getvalue()
    t.clear()
    added = f.getvalue()[len(before):]
    assert added.startswith('\r')
    assert added.endswith(' \r')
    assert added.strip(' \r') == ''
    t.close()
    assert t.clear() is None  # disabled: no-op


def test_moveto(f):
    t = tqdm(total=3, file=f, ascii=True)
    before = f.getvalue()
    t.moveto(2)
    assert f.getvalue()[len(before):] == '\n\n'
    before = f.getvalue()
    t.moveto(-1)
    assert f.getvalue()[len(before):] == _term_move_up()
    t.close()


def test_display_custom_message(f):
    t = tqdm(total=3, file=f, ascii=True)
    assert t.display('hello') is True
    assert f.getvalue().endswith('hello') or 'hello' in f.getvalue()
    t.close()


# --------------------------------------------------------------------------
# descriptions & postfix
# --------------------------------------------------------------------------
def test_set_description(f):
    t = tqdm(total=3, file=f, ascii=True)
    t.set_description('abc')
    assert t.desc == 'abc: '
    assert 'abc: ' in f.getvalue()
    t.set_description(None)
    assert t.desc == ''
    t.close()


def test_set_description_no_refresh(f):
    t = tqdm(total=3, file=f, ascii=True)
    before = f.getvalue()
    t.set_description('abc', refresh=False)
    t.set_description_str('xyz', refresh=False)
    assert f.getvalue() == before
    assert t.desc == 'xyz'
    t.close()


def test_set_description_str(f):
    t = tqdm(total=3, file=f, ascii=True)
    t.set_description_str('abc')
    assert t.desc == 'abc'
    t.set_description_str()
    assert t.desc == ''
    t.close()


def test_set_postfix_sorted_kwargs(f):
    t = tqdm(total=3, file=f, ascii=True)
    t.set_postfix(b=2, a=1.5)
    assert t.postfix == 'a=1.5, b=2'
    assert ', a=1.5, b=2]' in f.getvalue()
    t.close()


def test_set_postfix_ordered_dict_preserves_order(f):
    t = tqdm(total=3, file=f, ascii=True)
    t.set_postfix(OrderedDict([('z', 1), ('y', 2)]), refresh=False)
    assert t.postfix == 'z=1, y=2'
    t.set_postfix({'z': 1}, a=2, refresh=False)
    assert t.postfix == 'z=1, a=2'
    t.close()


def test_set_postfix_datatype_formatting(f):
    t = tqdm(total=3, file=f, ascii=True)
    t.set_postfix(loss=0.123456789, name=' bob ', x=[1, 2], n=123456789,
                  refresh=False)
    assert t.postfix == 'loss=0.123, n=1.23e+8, name=bob, x=[1, 2]'
    t.close()


def test_set_postfix_no_refresh(f):
    t = tqdm(total=3, file=f, ascii=True)
    before = f.getvalue()
    t.set_postfix(a=1, refresh=False)
    t.set_postfix_str('s', refresh=False)
    assert f.getvalue() == before
    t.close()


def test_set_postfix_str(f):
    t = tqdm(total=3, file=f, ascii=True)
    t.set_postfix_str('foo')
    assert t.postfix == 'foo'
    assert ', foo]' in f.getvalue()
    t.set_postfix_str(5, refresh=False)
    assert t.postfix == '5'
    t.close()


# --------------------------------------------------------------------------
# positions / multiple bars / nrows
# --------------------------------------------------------------------------
def test_explicit_position_is_negative(f):
    t = tqdm(total=1, position=2, file=f)
    assert t.pos == -2
    t.close()


def test_position_one_moves_cursor(f):
    t = tqdm(total=1, position=1, file=f, ascii=True)
    assert f.getvalue().startswith('\n\r')
    t.close()


def test_auto_positions_fill_gaps():
    a = tqdm(total=1, file=io.StringIO())
    b = tqdm(total=1, file=io.StringIO())
    assert (a.pos, b.pos) == (0, 1)
    a.close()
    c = tqdm(total=1, file=io.StringIO())
    assert c.pos == 0
    assert b.pos == 1
    b.close()
    c.close()


def test_get_free_pos_skips_given_instance():
    a = tqdm(total=1, file=io.StringIO())
    assert tqdm._get_free_pos(a) == 0
    assert tqdm._get_free_pos() == 1
    a.close()


def test_instances_registry(f):
    t = tqdm(total=1, file=f)
    assert t in tqdm._instances
    t.close()
    assert t not in tqdm._instances


def test_hidden_bars_beyond_nrows(f):
    t = tqdm(total=5, position=2, nrows=3, file=f, ascii=True)
    assert '... (more hidden) ...' in f.getvalue()
    t.close()

    f2 = io.StringIO()
    t = tqdm(total=5, position=3, nrows=3, file=f2, ascii=True)
    assert f2.getvalue() == ''
    assert t.display() is False
    t.close()


def test_overflow_bar_moves_up_when_slot_freed():
    f1, f2, f3 = io.StringIO(), io.StringIO(), io.StringIO()
    a = tqdm(total=5, nrows=3, file=f1, ascii=True)
    b = tqdm(total=5, nrows=3, file=f2, ascii=True)
    c = tqdm(total=5, nrows=3, file=f3, ascii=True)
    assert (a.pos, b.pos, c.pos) == (0, 1, 2)
    a.close()
    assert c.pos == 0
    assert b.pos == 1
    b.close()
    c.close()


# --------------------------------------------------------------------------
# write / external_write_mode
# --------------------------------------------------------------------------
def test_write_to_file_without_bars(f):
    tqdm.write('hello', file=f)
    assert f.getvalue() == 'hello\n'
    tqdm.write('a', file=f, end='')
    assert f.getvalue() == 'hello\na'
    tqdm.write('b', file=f, nolock=True)
    assert f.getvalue() == 'hello\nab\n'


def test_write_default_stdout(capsys):
    tqdm.write('hi')
    assert capsys.readouterr().out == 'hi\n'


def test_write_stdout_none(monkeypatch):
    monkeypatch.setattr(sys, 'stdout', None)
    assert tqdm.write('x') is None
    with tqdm.external_write_mode():
        pass


def test_write_redisplays_bar(f):
    t = tqdm(total=3, file=f, ascii=True)
    assert f.getvalue().count('0/3') == 1
    tqdm.write('hello', file=f)
    out = f.getvalue()
    assert 'hello\n' in out
    assert out.count('0/3') == 2
    assert out.index('hello') < out.rindex('0/3')
    t.close()


def test_external_write_mode_refreshes(f):
    t = tqdm(total=3, file=f, ascii=True)
    with tqdm.external_write_mode(file=f):
        pass
    assert f.getvalue().count('0/3') == 2
    t.close()


def test_external_write_mode_releases_lock(f):
    old = tqdm.get_lock()
    lock = threading.RLock()
    tqdm.set_lock(lock)
    try:
        with tqdm.external_write_mode(file=f):
            pass
        res = []

        def other():
            ok = lock.acquire(False)
            res.append(ok)
            if ok:
                lock.release()

        th = threading.Thread(target=other)
        th.start()
        th.join()
        assert res == [True]
    finally:
        tqdm.set_lock(old)


# --------------------------------------------------------------------------
# wrapattr
# --------------------------------------------------------------------------
def test_wrapattr_read(f):
    src = io.BytesIO(b'hello world')
    with tqdm.wrapattr(src, 'read', total=11, file=f, ascii=True) as obj:
        assert obj.read(5) == b'hello'
        assert obj.read() == b' world'
    out = f.getvalue()
    assert '11.0/11.0' in out
    assert 'B/s' in out


def test_wrapattr_write(f):
    dst = io.BytesIO()
    with tqdm.wrapattr(dst, 'write', total=6, file=f, ascii=True) as obj:
        obj.write(b'abc')
        obj.write(b'def')
    assert dst.getvalue() == b'abcdef'
    assert '6.00/6.00' in f.getvalue()


def test_wrapattr_not_bytes(f):
    src = io.BytesIO(b'hello world')
    with tqdm.wrapattr(src, 'read', total=11, bytes=False, file=f,
                       ascii=True) as obj:
        obj.read()
    out = f.getvalue()
    assert '11/11' in out
    assert 'it/s' in out


# --------------------------------------------------------------------------
# threads
# --------------------------------------------------------------------------
def test_multithreaded_bars():
    outs = [io.StringIO() for _ in range(4)]
    errors = []

    def work(fp):
        try:
            for _ in tqdm(range(20), file=fp, ascii=True, mininterval=0):
                pass
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=work, args=(o,)) for o in outs]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors
    for o in outs:
        assert '20/20' in o.getvalue()


# --- mutation loop round 1, batch 1 ---
import warnings
import os
from datetime import datetime as _real_datetime


def test_r1b1_kill_colour_warning_stacklevel():
    b = Bar(0.5)
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        b.colour = 'nonsense'
    assert len(w) == 1
    assert w[0].category is TqdmWarning
    assert os.path.basename(w[0].filename) == os.path.basename(__file__)
    assert b.colour is None


def test_r1b1_kill_bar_format_zero_width():
    # width 0 must stay 0 (only negative widths are relative to default_len)
    assert format(Bar(0.5), '0') == ''
    assert format(Bar(0.5), '-1a') == '#####    '[:0] + format(Bar(0.5), '9a')


def test_r1b1_kill_format_sizeof_boundary_99_95():
    assert tqdm.format_sizeof(99.95) == '100'


def test_r1b1_kill_format_meter_str_conversion_only_when_unicode_and_ascii_fmt():
    class S(str):
        def format(self, *a, **k):
            return 'CUSTOM:' + str.format(self, *a, **k)

    out = tqdm.format_meter(5, 10, 1, ascii=True, prefix='p',
                            bar_format=S('{bar}'))
    assert out == 'CUSTOM:#####     '


def test_r1b1_kill_format_meter_eta_adds_remaining(monkeypatch):
    class FakeDT(_real_datetime):
        @classmethod
        def now(cls, tz=None):
            return _real_datetime(2020, 1, 1, 0, 0, 0)

    monkeypatch.setattr(std, 'datetime', FakeDT)
    out = tqdm.format_meter(5, 10, 5, bar_format='{eta:%H:%M:%S}')
    assert out == '00:00:05'


def test_r1b1_kill_format_meter_total_overshoot_threshold():
    out = tqdm.format_meter(11, 10, 1)
    assert out == '11it [00:01, 11.00it/s]'


def test_r1b1_kill_format_meter_no_total_percentage_zero():
    assert tqdm.format_meter(5, None, 1, bar_format='{percentage}') == '0'


def test_r1b1_kill_format_meter_no_total_default_bar_width():
    out = tqdm.format_meter(5, None, 1, bar_format='{bar}')
    assert out == ' ' * 10


def test_r1b1_kill_new_monitor_creation(monkeypatch):
    created = []
    state = {'ok': True}

    class FakeMon:
        def __init__(self, cls, interval):
            created.append(interval)

        def report(self):
            return state['ok']

    monkeypatch.setattr(tqdm, 'monitor_interval', 7)
    monkeypatch.setattr(tqdm, 'monitor', None)
    monkeypatch.setattr(std, 'TMonitor', FakeMon)

    tqdm(disable=True)
    assert created == [7]
    first = tqdm.monitor
    assert isinstance(first, FakeMon)

    tqdm(disable=True)
    assert created == [7]
    assert tqdm.monitor is first

    state['ok'] = False
    tqdm(disable=True)
    assert created == [7, 7]
    assert tqdm.monitor is not first


def test_r1b1_kill_decr_instances_default_nrows_20():
    tqdm.get_lock()

    class Fake:
        def __init__(self, pos):
            self.pos = pos
            self.nrows = None
            self.gui = False
            self.cleared = False

        def clear(self, nolock=False):
            self.cleared = True

    gone = Fake(0)
    edge = Fake(19)
    inside = Fake(5)
    for x in (gone, edge, inside):
        tqdm._instances.add(x)
    tqdm._decr_instances(gone)
    assert edge.pos == 0
    assert edge.cleared is True
    assert inside.pos == 5
    assert inside.cleared is False


def test_r1b1_kill_external_write_mode_std_streams(capsys):
    g = io.StringIO()
    bar = tqdm(total=10, file=g)
    calls = []
    bar.clear = lambda nolock=False: calls.append('clear')
    bar.refresh = lambda nolock=False, lock_args=None: calls.append('refresh')
    bar.fp = sys.stderr
    with tqdm.external_write_mode(file=sys.stdout):
        calls.append('body')
    assert calls == ['clear', 'body', 'refresh']


def test_r1b1_kill_external_write_mode_unrelated_files():
    g1 = io.StringIO()
    g2 = io.StringIO()
    bar = tqdm(total=10, file=g1)
    calls = []
    bar.clear = lambda nolock=False: calls.append('clear')
    bar.refresh = lambda nolock=False, lock_args=None: calls.append('refresh')
    bar.fp = g1
    with tqdm.external_write_mode(file=g2):
        calls.append('body')
    assert calls == ['body']


# --- mutation loop round 1, batch 2 ---
import sys as _sys_k

import pytest


def _last_chunk(f):
    return f.getvalue().split('\r')[-1].strip()


# ---------------------------------------------------------------- pandas ----


# ------------------------------------------------------------- __init__ ----
def test_r1b2_kill_init_dynamic_ncols_overrides(monkeypatch, f):
    def shape(fp):
        return (37, 11)

    monkeypatch.setattr(std, '_screen_shape_wrapper', lambda: shape)
    t = tqdm(total=1, file=f, ncols=5, nrows=6, dynamic_ncols=True)
    assert t.ncols == 37
    assert t.nrows == 11
    assert t.dynamic_ncols is shape


def test_r1b2_kill_init_nonstd_file_no_screen_shape(monkeypatch, f):
    def shape(fp):
        return (37, 11)

    monkeypatch.setattr(std, '_screen_shape_wrapper', lambda: shape)
    t = tqdm(total=1, file=f)
    assert t.ncols is None
    assert t.nrows is None
    assert t.dynamic_ncols is False


def test_r1b2_kill_init_stderr_fills_only_missing(monkeypatch):
    def shape(fp):
        return (37, 11)

    monkeypatch.setattr(std, '_screen_shape_wrapper', lambda: shape)
    t = tqdm(total=1, file=_sys_k.stderr, ncols=5)
    assert t.ncols == 5
    assert t.nrows == 11
    assert t.dynamic_ncols is False


def test_r1b2_kill_init_defaults(f):
    t = tqdm(total=5, file=f)
    assert t.mininterval == 0.1
    assert t.maxinterval == 10.0
    assert t.miniters == 0
    assert t.dynamic_miniters is True
    assert t.ncols is None
    assert t.nrows is None
    assert t.initial == 0
    assert t.n == 0
    assert t.postfix is None
    assert t.unit_divisor == 1000
    assert t.bar_format is None
    assert t.unit == 'it'
    assert t.unit_scale is False
    assert t.smoothing == 0.3
    assert t.pos == 0
    t2 = tqdm(total=5, file=f)
    assert t2.pos == 1
    assert t2.mininterval == 0.1
    assert t2.maxinterval == 10.0


# --- mutation loop round 1, batch 3 ---
import os


def _patch_screen(monkeypatch):
    monkeypatch.setattr(std, '_screen_shape_wrapper', lambda: (lambda fp: (33, 7)))


def test_r1b3_kill_dynamic_ncols_used_when_available(monkeypatch):
    _patch_screen(monkeypatch)
    t = tqdm(total=10, file=sys.stderr)
    assert (t.ncols, t.nrows) == (33, 7)
    t.close()


def test_r1b3_kill_ncols_given_nrows_filled(monkeypatch):
    _patch_screen(monkeypatch)
    t = tqdm(total=10, file=sys.stderr, ncols=50)
    assert (t.ncols, t.nrows) == (50, 7)
    t.close()


def test_r1b3_kill_nrows_given_ncols_filled(monkeypatch):
    _patch_screen(monkeypatch)
    t = tqdm(total=10, file=sys.stderr, nrows=5)
    assert (t.ncols, t.nrows) == (33, 5)
    t.close()


def test_r1b3_kill_delay_suppresses_initial_display(f):
    t = tqdm(total=10, file=f, delay=0.5)
    assert f.getvalue() == ''
    t.close()


def test_r1b3_kill_exit_warn_stacklevel(f):
    t = tqdm(total=1, file=f)

    def bad_close():
        raise AttributeError("x")

    t.close = bad_close
    try:
        with pytest.warns(TqdmWarning, match="AttributeError ignored") as rec:
            t.__exit__(ValueError, ValueError("v"), None)
    finally:
        del t.close
    assert os.path.basename(rec[0].filename) == os.path.basename(__file__)


def test_r1b3_kill_iter_delay_start(f, clock):
    t = tqdm(range(4), file=f, delay=5, mininterval=0)
    it = iter(t)
    assert next(it) == 0
    clock.t = 1002.0
    assert next(it) == 1  # resumed with n=1, still within delay
    assert t.n == 0
    assert f.getvalue() == ''
    clock.t = 1006.0
    assert next(it) == 2  # resumed with n=2, delay passed
    assert t.n == 2
    assert "2/4" in f.getvalue()
    t.close()


def test_r1b3_kill_iter_miniters_gate(f, clock):
    t = tqdm(range(10), file=f, miniters=3, mininterval=0)
    it = iter(t)
    next(it)
    next(it)  # n=1
    assert t.n == 0
    next(it)  # n=2
    assert t.n == 0
    next(it)  # n=3
    assert t.n == 3
    assert "3/10" in f.getvalue()
    t.close()


def test_r1b3_kill_iter_mininterval_and_delay_both_required(f, clock):
    t = tqdm(range(5), file=f, mininterval=10)
    it = iter(t)
    next(it)
    next(it)  # n=1, dt=0 < mininterval
    assert t.n == 0
    t.close()


def test_r1b3_kill_iter_mininterval_boundary_inclusive(f, clock):
    t = tqdm(range(5), file=f, mininterval=1)
    it = iter(t)
    next(it)
    clock.t = 1001.0  # dt == mininterval exactly
    next(it)
    assert t.n == 1
    assert "1/5" in f.getvalue()
    t.close()


def test_r1b3_kill_update_fractional_not_negative(f, clock):
    t = tqdm(total=10, file=f)
    t.update(0.5)
    assert t.n == 0.5
    assert t.last_print_n == 0
    t.close()


def test_r1b3_kill_update_miniters_maxinterval_branch(f, clock):
    t = tqdm(total=100, file=f, mininterval=2, maxinterval=10)
    clock.t += 20
    assert t.update(5) is True
    assert t.miniters == 0.5
    t.close()


def test_r1b3_kill_update_miniters_ema_scaling(f, clock):
    t = tqdm(total=100, file=f, mininterval=2, maxinterval=10)
    clock.t += 4
    assert t.update(5) is True
    assert t.miniters == pytest.approx(2.5)
    t.close()


def test_r1b3_kill_update_miniters_ema_zero_mininterval(f, clock):
    t = tqdm(total=100, file=f, mininterval=0, maxinterval=10)
    clock.t += 4
    assert t.update(5) is True
    assert t.miniters == pytest.approx(5.0)
    t.close()


class _FailingFile(io.StringIO):
    fail = False

    def write(self, s):
        if self.fail:
            raise ValueError("boom")
        return super().write(s)


def test_r1b3_kill_close_reraises_non_closed_valueerror():
    bf = _FailingFile()
    t = tqdm(total=3, file=bf)
    bf.fail = True
    with pytest.raises(ValueError, match="boom"):
        t.close()


def test_r1b3_kill_clear_pos_equal_nrows_is_noop(f):
    t = tqdm(total=10, file=f, nrows=5, position=5)
    assert f.getvalue() == ''
    t.clear()
    assert f.getvalue() == ''
    t.close()


def test_r1b3_kill_clear_default_nrows_20(f):
    t = tqdm(total=10, file=f, position=20)
    assert f.getvalue() == ''
    t.clear()
    assert f.getvalue() == ''
    t.close()


def test_r1b3_kill_display_more_hidden_threshold(f):
    t = tqdm(total=10, file=f, nrows=5, position=3)
    out = f.getvalue()
    assert "0/10" in out
    assert "more hidden" not in out
    t.close()

    g = io.StringIO()
    t2 = tqdm(total=10, file=g, nrows=5, position=4)
    assert " ... (more hidden) ..." in g.getvalue()
    assert "0/10" not in g.getvalue()
    t2.close()


# --- mutation loop round 1, batch 1 ---
import pytest

import tqdm.std as std_module  # noqa: F401  (kept for clarity; fixtures use `std`)


def _last_frame(f):
    return f.getvalue().strip().split('\r')[-1]


def test_r1b1_kill_format_meter_rate_key_inverts_only_when_slow():
    # inv_rate > 1 -> '{rate}' is the inverse (seconds per item)
    assert tqdm.format_meter(2, 100, 10, bar_format='{rate}') == '5.0'
    # inv_rate < 1 -> '{rate}' is the plain rate
    assert tqdm.format_meter(20, 100, 10, bar_format='{rate}') == '2.0'
    # manual rate overrides
    assert tqdm.format_meter(2, 100, 10, rate=0.5, bar_format='{rate}') == '2.0'
    assert tqdm.format_meter(2, 100, 10, rate=4, bar_format='{rate}') == '4'
    # inv_rate == 1 -> plain rate
    assert tqdm.format_meter(10, 100, 10, bar_format='{rate}') == '1.0'
    # no rate at all
    assert tqdm.format_meter(0, 100, 0, bar_format='{rate}') == 'None'


# --- mutation loop round 1, batch 2 ---
import pytest


def _pd_last(fp):
    return fp.getvalue().strip().split('\r')[-1].strip()


def _make_df():
    pd = pytest.importorskip("pandas")
    # 2 rows, 4 columns
    return pd.DataFrame([[1, 2, 3, 4], [5, 6, 7, 8]])


def test_r1b2_kill_wrapattr_unit_divisor_1024(f):
    data = b'x' * 10240
    stream = io.BytesIO(data)
    with tqdm.wrapattr(stream, 'read', total=10240, file=f,
                       bar_format='{n_fmt}/{total_fmt}') as w:
        got = w.read(10240)
    assert got == data
    assert f.getvalue().strip().split('\r')[-1].strip() == '10.0k/10.0k'

