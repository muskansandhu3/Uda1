"""A single ledger for the current application session."""
from decimal import Decimal
from operator import add, sub

from transaction.transaction import Transaction
from transaction.transaction_category import TransactionCategory


class Balance:
    _instance = None
    # Each strategy takes (current balance, positive amount) and returns the new total.
    _strategies = {TransactionCategory.INCOME: add, TransactionCategory.EXPENSE: sub}

    def __init__(self):
        raise RuntimeError("Use Balance.get_instance()")

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            instance = object.__new__(cls)
            instance.reset()
            cls._instance = instance
        return cls._instance

    def reset(self):
        """Start a fresh session, clearing subscriptions as well as funds."""
        self._total = Decimal("0.00")
        self._observers = []

    def register_observer(self, observer):
        if observer not in self._observers:
            self._observers.append(observer)

    def remove_observer(self, observer):
        self._observers.remove(observer)

    def add_income(self, amount):
        self.apply_transaction(Transaction(amount, TransactionCategory.INCOME))

    def add_expense(self, amount):
        self.apply_transaction(Transaction(amount, TransactionCategory.EXPENSE))

    def apply_transaction(self, transaction):
        if not isinstance(transaction.category, TransactionCategory):
            raise ValueError("Unsupported transaction category")
        strategy = self._strategies[transaction.category]
        self._total = strategy(self._total, transaction.amount)
        for observer in tuple(self._observers):
            observer.update(self._total, transaction)

    def get_balance(self):
        return self._total

    def summary(self):
        return f"Net balance: ${self._total:,.2f}"
