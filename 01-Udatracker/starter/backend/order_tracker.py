# This module contains the OrderTracker class, which encapsulates the core
# business logic for managing orders.

class OrderTracker:
    """
    Manages customer orders, providing functionalities to add, update,
    and retrieve order information.
    """
    def __init__(self, storage):
        required_methods = ['save_order', 'get_order', 'get_all_orders']
        for method in required_methods:
            if not hasattr(storage, method) or not callable(getattr(storage, method)):
                raise TypeError(f"Storage object must implement a callable '{method}' method.")
        self.storage = storage

    @staticmethod
    def _status(value):
        if value not in ("pending", "processing", "shipped", "delivered", "cancelled"):
            raise ValueError("Invalid order status.")
        return value

    def add_order(self, order_id, item_name, quantity, customer_id, status="pending"):
        for field in (order_id, item_name, customer_id):
            if not isinstance(field, str) or not field.strip():
                raise ValueError("Order ID, item name and customer ID are required.")
        order_id = order_id.strip()
        if "/" in order_id or order_id in (".", ".."):
            raise ValueError("Invalid order ID.")
        if type(quantity) is not int or quantity < 1:
            raise ValueError("Quantity must be a positive integer.")
        if self.storage.get_order(order_id) is not None:
            raise DuplicateOrder(f"Order with ID '{order_id}' already exists.")
        order = dict(order_id=order_id, item_name=item_name.strip(), quantity=quantity,
                     customer_id=customer_id.strip(), status=self._status(status))
        self.storage.save_order(order_id, order)
        return order

    def get_order_by_id(self, order_id):
        return self.storage.get_order(order_id)

    def update_order_status(self, order_id, new_status):
        order = self.get_order_by_id(order_id)
        if order is None:
            raise KeyError(order_id)
        order["status"] = self._status(new_status)
        self.storage.save_order(order_id, order)
        return order

    def list_all_orders(self):
        return list(self.storage.get_all_orders().values())

    def list_orders_by_status(self, status):
        return [order for order in self.list_all_orders() if order["status"] == status]


class DuplicateOrder(ValueError):
    """The supplied order ID is already in use."""
