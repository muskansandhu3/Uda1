from flask import Flask, request, jsonify, send_from_directory
from backend.order_tracker import OrderTracker, DuplicateOrder
from backend.in_memory_storage import InMemoryStorage

app = Flask(__name__, static_folder='../frontend')
in_memory_storage = InMemoryStorage()
order_tracker = OrderTracker(in_memory_storage)

@app.route('/')
def serve_index():
    return send_from_directory(app.static_folder, 'index.html')

@app.route('/<path:filename>')
def serve_static(filename):
    return send_from_directory(app.static_folder, filename)


def payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object.")
    return data


@app.errorhandler(ValueError)
def invalid_order(error):
    return jsonify(error=str(error)), 409 if isinstance(error, DuplicateOrder) else 400


@app.post('/api/orders')
def add_order_api():
    data = payload()
    order = order_tracker.add_order(
        data.get("order_id"), data.get("item_name"), data.get("quantity"),
        data.get("customer_id"), data.get("status", "pending")
    )
    return jsonify(order), 201


@app.get('/api/orders/<order_id>')
def get_order_api(order_id):
    order = order_tracker.get_order_by_id(order_id)
    if order is None:
        return jsonify(error="Order not found."), 404
    return jsonify(order)


@app.put('/api/orders/<order_id>/status')
def update_order_status_api(order_id):
    try:
        return jsonify(order_tracker.update_order_status(order_id, payload().get("new_status")))
    except KeyError:
        return jsonify(error="Order not found."), 404


@app.get('/api/orders')
def list_orders_api():
    status = request.args.get("status")
    if status:
        return jsonify(order_tracker.list_orders_by_status(status))
    return jsonify(order_tracker.list_all_orders())


if __name__ == '__main__':
    app.run()
