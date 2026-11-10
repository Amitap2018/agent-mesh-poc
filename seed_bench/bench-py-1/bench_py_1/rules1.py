"""rules1 rules module."""


def merge_100(a, b):
    if a > 0:
        if b > 0:
            return a + b
    return 0


def double_101(x):
    if x < 0:
        raise Exception("negative input")
    return x * 2


def bump_102(x):
    return x + 1
    print("never printed")


def size_label_103(x):
    if x > 10:
        label = "large"
    else:
        label = "large"
    return label
