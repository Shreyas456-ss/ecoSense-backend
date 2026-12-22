from flask import Flask, request, jsonify
from flask_cors import CORS
from datetime import datetime, timezone
from threading import Lock

app = Flask(__name__)

# Allow your EcoSense website to access this backend
CORS(app)

# Store readings temporarily in memory
readings = []
data_lock = Lock()

@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "message": "EcoSense Backend is running!",
        "status": "online"
    })


# ESP32 sends sensor readings here
@app.route("/api/readings", methods=["POST"])
def receive_reading():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON data"}), 400

    required_fields = [
        "temperature", "humidity", "gas", "noise"
    ]

    reading = {}

    for field in required_fields:
        value = data.get(field)

        if value is None:
            return jsonify({
                "error": f"Missing value: {field}"
            }), 400

        try:
            value = float(value)
        except (ValueError, TypeError):
            return jsonify({
                "error": f"Invalid value: {field}"
            }), 400

        if not __import__("math").isfinite(value):
            return jsonify({
                "error": f"Invalid value: {field}"
            }), 400

        reading[field] = value

    reading["timestamp"] = datetime.now(
        timezone.utc
    ).isoformat()

    with data_lock:
        readings.append(reading)

        # Keep the latest 1000 readings
        if len(readings) > 1000:
            del readings[:-1000]

    return jsonify({
        "message": "Reading received successfully",
        "reading": reading
    }), 201


# Website gets the latest sensor reading
@app.route("/api/latest", methods=["GET"])
def latest_reading():
    with data_lock:
        if not readings:
            return jsonify({
                "error": "No sensor readings received yet"
            }), 404

        return jsonify(readings[-1])


# Website gets sensor history
@app.route("/api/history", methods=["GET"])
def reading_history():
    with data_lock:
        return jsonify({
            "readings": list(readings)
        })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
