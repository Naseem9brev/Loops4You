"""Core calculator functions."""


def add(a, b):
    """Return the sum of a and b."""
    return a + b


def multiply(a, b):
    """Return the product of a and b.

    NOTE: deliberately broken so green-gate / done-criteria have a failing
    check to roll back / fail against. Fix: return a * b.
    """
    return a + b  # bug: should be a * b
