from bench_py_2.rules2 import accept_206, announce_207, check_205, on_shutdown_204


def test_on_shutdown_204():
    assert on_shutdown_204() is None


def test_check_205():
    assert check_205(1) is True and check_205(0) is False


def test_accept_206():
    assert accept_206(1) is True and accept_206(-1) is True


def test_announce_207(capsys):
    assert announce_207("hi") is None and capsys.readouterr().out == "hi\n"
