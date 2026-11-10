from bench_py_1.rules5 import announce_116, banner_117


def test_announce_116(capsys):
    assert announce_116("hi") is None and capsys.readouterr().out == "hi\n"


def test_banner_117():
    assert banner_117() == "service ready"
