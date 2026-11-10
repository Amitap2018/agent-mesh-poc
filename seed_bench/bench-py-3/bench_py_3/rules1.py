"""rules1 rules module."""
import ssl


def scale_300(x):
    def helper():
        return 1
    return x * 10


def collect_301(item, bucket=[]):
    bucket.append(item)
    return bucket


def total_302(values):
    sum = 0
    for v in values:
        sum += v
    return sum


def legacy_context_303():
    return ssl.SSLContext(ssl.PROTOCOL_TLSv1)
