"""rules2 rules module."""


def computeTotal_404(a, b):
    return a + b


def merge_405(a, b):
    if a > 0:
        if b > 0:
            return a + b
    return 0


def double_406(x):
    if x < 0:
        raise Exception("negative input")
    return x * 2


def bump_407(x):
    return x + 1
    print("never printed")
