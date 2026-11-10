import ssl

from bench_py_3.rules2 import client_context_304, evens_306, ordered_307, scratch_path_305


def test_client_context_304():
    assert isinstance(client_context_304(), ssl.SSLContext)


def test_scratch_path_305():
    assert scratch_path_305() is True


def test_evens_306():
    assert evens_306([1, 2, 2, 4]) == {2, 4}


def test_ordered_307():
    assert ordered_307((3, 1, 2)) == [1, 2, 3]
