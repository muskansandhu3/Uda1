import unittest
from decimal import Decimal
from unittest.mock import Mock, patch

from balance.balance import Balance
from balance.balance_observer import LowBalanceAlertObserver, PrintObserver


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.account = Balance.get_instance()
        self.account.reset()

    def test_prevent_second_ledger(self):
        with self.assertRaises(RuntimeError):
            Balance()

    def test_decimal_strategies(self):
        self.account.add_income(0.30)
        self.account.add_expense(0.10)
        self.assertEqual(self.account.get_balance(), Decimal("0.20"))
        self.assertEqual(self.account.summary(), "Net balance: $0.20")

    def test_invalid_amount_never_posts(self):
        listener = Mock()
        self.account.register_observer(listener)
        for amount in [0, -10, 1.005, "NaN", "Infinity", None]:
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                self.account.add_expense(amount)
        listener.update.assert_not_called()
        self.assertEqual(self.account.get_balance(), 0)

    def test_subscription_lifetime(self):
        listener = Mock()
        self.account.register_observer(listener)
        self.account.register_observer(listener)
        self.account.add_income(25)
        self.account.remove_observer(listener)
        self.account.add_income(15)
        self.account.register_observer(listener)
        self.account.reset()
        self.account.add_income(10)
        listener.update.assert_called_once()
        self.assertEqual(listener.update.call_args.args[0], 25)

    @patch("builtins.print")
    def test_exact_threshold(self, output):
        alert = LowBalanceAlertObserver(75)
        self.account.register_observer(alert)
        self.account.register_observer(PrintObserver())
        self.account.add_income(75)
        self.assertFalse(alert.alert_triggered)
        output.assert_called_once_with("Income $75.00 | Balance $75.00")
