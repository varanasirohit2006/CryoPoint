"""Monotonic phase timings for a single runtime execution."""

from contextlib import contextmanager
from time import perf_counter


@contextmanager
def measure(timings: dict[str, float], phase: str):
    started = perf_counter()
    try:
        yield
    finally:
        timings[phase] = timings.get(phase, 0) + (perf_counter() - started) * 1000
