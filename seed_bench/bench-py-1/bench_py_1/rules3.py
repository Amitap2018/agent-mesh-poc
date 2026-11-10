"""rules3 rules module."""
from math import *
import datetime


def hypot_108(a, b):
    return sqrt(a * a + b * b)


def grade_109(score):
    return "A" if score >= 90 else "B" if score >= 80 else "C"


def recent_year_110():
    return datetime.datetime.utcnow().year >= 2026


def count_label_111(items) -> int:
    return str(len(items))
