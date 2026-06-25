"""Tests for calc.core."""

import unittest

from calc.core import add, multiply


class TestAdd(unittest.TestCase):
    def test_add_passes(self):
        # This one passes.
        self.assertEqual(add(2, 3), 5)


class TestMultiply(unittest.TestCase):
    def test_multiply_fails(self):
        # This one is deliberately broken until calc/core.py is fixed.
        self.assertEqual(multiply(2, 3), 6)


if __name__ == "__main__":
    unittest.main()
