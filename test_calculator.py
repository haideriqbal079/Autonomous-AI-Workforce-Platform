"""Unit tests for the calculator module."""

import pytest

from calculator import Calculator, CalculatorError


@pytest.fixture
def calc() -> Calculator:
    return Calculator()


class TestAdd:
    def test_add_positive_numbers(self, calc: Calculator) -> None:
        assert calc.add(2, 3) == 5.0

    def test_add_negative_numbers(self, calc: Calculator) -> None:
        assert calc.add(-2, -3) == -5.0

    def test_add_mixed_signs(self, calc: Calculator) -> None:
        assert calc.add(-2, 3) == 1.0

    def test_add_floats(self, calc: Calculator) -> None:
        assert calc.add(1.5, 2.5) == 4.0

    def test_add_zero(self, calc: Calculator) -> None:
        assert calc.add(0, 0) == 0.0


class TestSubtract:
    def test_subtract_positive(self, calc: Calculator) -> None:
        assert calc.subtract(5, 3) == 2.0

    def test_subtract_negative_result(self, calc: Calculator) -> None:
        assert calc.subtract(3, 5) == -2.0

    def test_subtract_floats(self, calc: Calculator) -> None:
        assert calc.subtract(5.5, 2.2) == 3.3


class TestMultiply:
    def test_multiply_positive(self, calc: Calculator) -> None:
        assert calc.multiply(3, 4) == 12.0

    def test_multiply_negative(self, calc: Calculator) -> None:
        assert calc.multiply(-3, 4) == -12.0

    def test_multiply_both_negative(self, calc: Calculator) -> None:
        assert calc.multiply(-3, -4) == 12.0

    def test_multiply_by_zero(self, calc: Calculator) -> None:
        assert calc.multiply(5, 0) == 0.0

    def test_multiply_floats(self, calc: Calculator) -> None:
        assert calc.multiply(1.5, 2) == 3.0


class TestDivide:
    def test_divide_positive(self, calc: Calculator) -> None:
        assert calc.divide(10, 2) == 5.0

    def test_divide_negative(self, calc: Calculator) -> None:
        assert calc.divide(-10, 2) == -5.0

    def test_divide_floats(self, calc: Calculator) -> None:
        assert calc.divide(7.5, 2.5) == 3.0

    def test_divide_by_zero_raises(self, calc: Calculator) -> None:
        with pytest.raises(CalculatorError, match="division by zero"):
            calc.divide(5, 0)

    def test_divide_by_zero_float_raises(self, calc: Calculator) -> None:
        with pytest.raises(CalculatorError, match="division by zero"):
            calc.divide(5, 0.0)


class TestInputValidation:
    def test_rejects_string_input(self, calc: Calculator) -> None:
        with pytest.raises(CalculatorError, match="must be a number"):
            calc.add("2", 3)  # type: ignore[arg-type]

    def test_rejects_none_input(self, calc: Calculator) -> None:
        with pytest.raises(CalculatorError, match="must be a number"):
            calc.add(None, 3)  # type: ignore[arg-type]

    def test_rejects_list_input(self, calc: Calculator) -> None:
        with pytest.raises(CalculatorError, match="must be a number"):
            calc.add([1], 3)  # type: ignore[arg-type]

    def test_rejects_bool_input(self, calc: Calculator) -> None:
        with pytest.raises(CalculatorError, match="must be a number"):
            calc.add(True, 3)

    def test_accepts_int(self, calc: Calculator) -> None:
        assert calc.add(2, 3) == 5.0

    def test_accepts_float(self, calc: Calculator) -> None:
        assert calc.add(2.0, 3.0) == 5.0
