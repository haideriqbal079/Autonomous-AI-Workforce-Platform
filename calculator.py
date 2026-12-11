"""Simple calculator supporting addition, subtraction, multiplication, division.

Provides input validation and clear error handling for all operations.
"""

from __future__ import annotations

import numbers


class CalculatorError(ValueError):
    """Raised when an invalid calculation is requested."""


class Calculator:
    """Basic four-function calculator with validation and error handling."""

    def _validate(self, value: object, name: str) -> float:
        """Coerce ``value`` to float, rejecting non-numeric input."""
        if isinstance(value, bool) or not isinstance(value, numbers.Number):
            raise CalculatorError(f"{name} must be a number, got {type(value).__name__}")
        return float(value)

    def add(self, a: object, b: object) -> float:
        """Return the sum of ``a`` and ``b``."""
        x = self._validate(a, "a")
        y = self._validate(b, "b")
        return x + y

    def subtract(self, a: object, b: object) -> float:
        """Return ``a`` minus ``b``."""
        x = self._validate(a, "a")
        y = self._validate(b, "b")
        return x - y

    def multiply(self, a: object, b: object) -> float:
        """Return the product of ``a`` and ``b``."""
        x = self._validate(a, "a")
        y = self._validate(b, "b")
        return x * y

    def divide(self, a: object, b: object) -> float:
        """Return ``a`` divided by ``b``.

        Raises :class:`CalculatorError` when ``b`` is zero.
        """
        x = self._validate(a, "a")
        y = self._validate(b, "b")
        if y == 0:
            raise CalculatorError("division by zero is not allowed")
        return x / y


__all__ = ["Calculator", "CalculatorError"]
