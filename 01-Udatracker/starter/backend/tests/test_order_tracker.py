import pytest
from unittest.mock import Mock
from ..order_tracker import OrderTracker

# --- Fixtures for Unit Tests ---

@pytest.fixture
def mock_storage():
    """
    Provides a mock storage object for tests.
    This mock will be configured to simulate various storage behaviors.
    """
    mock = Mock()
    # By default, mock get_order to return None (no order found)
    mock.get_order.return_value = None
    # By default, mock get_all_orders to return an empty dict
    mock.get_all_orders.return_value = {}
    return mock

@pytest.fixture
def order_tracker(mock_storage):
    """
    Provides an OrderTracker instance initialized with the mock_storage.
    """
    return OrderTracker(mock_storage)


@pytest.fixture
def order():
    return dict(order_id="A1", customer_id="C1", item_name="Desk", quantity=2)


def test_default_status(order_tracker, mock_storage, order):
    result = order_tracker.add_order(**order)
    assert result == dict(order, status="pending")
    mock_storage.save_order.assert_called_once_with("A1", result)


def test_duplicate(order_tracker, mock_storage, order):
    mock_storage.get_order.return_value = order
    with pytest.raises(ValueError, match="already exists"):
        order_tracker.add_order(**order)
    mock_storage.save_order.assert_not_called()


@pytest.mark.parametrize("quantity", [True, -1, 0, 1.5, "1"])
def test_bad_quantity(order_tracker, mock_storage, order, quantity):
    order["quantity"] = quantity
    with pytest.raises(ValueError):
        order_tracker.add_order(**order)
    mock_storage.save_order.assert_not_called()


def test_lookup(order_tracker, mock_storage, order):
    mock_storage.get_order.return_value = order
    assert order_tracker.get_order_by_id("A1") == order
    mock_storage.get_order.assert_called_once_with("A1")


def test_missing_order(order_tracker, mock_storage):
    assert order_tracker.get_order_by_id("missing") is None
    with pytest.raises(KeyError):
        order_tracker.update_order_status("missing", "shipped")
    mock_storage.save_order.assert_not_called()


def test_ship(order_tracker, mock_storage, order):
    mock_storage.get_order.return_value = dict(order, status="pending")
    order_tracker.update_order_status("A1", "shipped")
    mock_storage.save_order.assert_called_once_with("A1", dict(order, status="shipped"))


def test_lists(order_tracker, mock_storage, order):
    assert order_tracker.list_all_orders() == []
    first = dict(order, status="shipped")
    second = dict(order, order_id="A2", status="pending")
    mock_storage.get_all_orders.return_value = {"A1": first, "A2": second}
    assert order_tracker.list_all_orders() == [first, second]
    assert order_tracker.list_orders_by_status("pending") == [second]
    assert order_tracker.list_orders_by_status("processing") == []
