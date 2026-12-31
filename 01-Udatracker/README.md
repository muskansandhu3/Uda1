# Udatracker

Run these commands from the project directory with Python 3.12 in a virtual environment.

```sh
cd starter
python -m pip install -r backend/requirements.txt
python -m pytest -q
python -m backend.app
```

Open http://127.0.0.1:5000/ and add an order. Search by ID, change the status to shipped, then filter by pending. The order should disappear until you refresh the list. Restarting the server clears all orders.

The tracker checks IDs and positive whole quantities before saving. The Flask routes return 400 for invalid input, 404 for a missing order and 409 for a duplicate ID. Unit tests use mock storage. API tests exercise Flask against a fresh in-memory store for each test.
