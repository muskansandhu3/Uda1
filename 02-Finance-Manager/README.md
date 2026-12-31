# Personal Finance Manager

From this folder, run the following with Python 3.10 or newer. No third-party packages are required.

```sh
cd starter
python -m unittest discover
python main.py
```

The example starts at zero. The first expense leaves $50 and triggers the $75 warning. The next deposit clears it. The last entry is invoice INV-98765 for $1,200, bringing the balance to $1,375.

## Design reflection

An invoice and a regular deposit affect the total in the same way. The adapter translates freelance income once, so the ledger has no dependency on the platform's invoice fields. The trade-off is that a transaction alone cannot identify a duplicate invoice. A real import would need to retain invoice IDs.

The balance is a singleton because the demo has one account. Tests reset both its total and subscriptions so an observer cannot leak into the next test. An application with multiple users would need separate account instances.

The Strategy pattern uses two functions, addition and subtraction, selected by category. A positive amount always has one meaning, and the category determines the direction. Decimal arithmetic keeps cents exact. Both strategies share the same validation and notification path.

Observers receive the updated total. Printing and low-balance warnings can be switched off independently. The comparison is strictly below the threshold, so a balance of exactly $75 produces no warning.
