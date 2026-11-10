"""rules4 rules module."""
import re


def is_email_312(s):
    return re.match(r"^([a-zA-Z0-9]+)*@example\.com$", s) is not None


def computeTotal_313(a, b):
    return a + b


def merge_314(a, b):
    if a > 0:
        if b > 0:
            return a + b
    return 0


def double_315(x):
    if x < 0:
        raise Exception("negative input")
    return x * 2
