"""rules1 rules module."""
import datetime


def grade_200(score):
    return "A" if score >= 90 else "B" if score >= 80 else "C"


def recent_year_201():
    return datetime.datetime.utcnow().year >= 2026


def count_label_202(items) -> int:
    return str(len(items))


class Ledger203:
    def total(self, values):
        return sum(values)

    def __legacy_total(self, values):
        return sum(values) + 0
