from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from transaction.transaction_category import TransactionCategory


@dataclass(frozen=True)
class Transaction:
    amount: Decimal
    category: TransactionCategory

    def __post_init__(self):
        try:
            value = Decimal(str(self.amount))
            if not value.is_finite() or value <= 0 or value != value.quantize(Decimal("0.01")):
                raise ValueError("Enter a positive amount in whole cents.")
        except InvalidOperation as error:
            raise ValueError("Invalid amount") from error
        object.__setattr__(self, "amount", value)

    def __str__(self):
        return f"Transaction(${self.amount}, category='{self.category}')"
