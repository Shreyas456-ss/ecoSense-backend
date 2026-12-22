
from flask import Flask, request, jsonify
from flask_cors import CORS
from datetime import datetime, timezone
from threading import Lock
import math

app = Flask(__name__)

# Allow the EcoSense website to communicate with this backend
CORS(app)

# Temporary storage for sensor readings
readings = []
data_lock = Lock()


def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


# Check whether the backend is running
@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "message": "EcoSense Backend is running!",
        "status": "online"
    })


# Receive sensor readings from ESP32
@app.route("/api/readings", methods=["POST"])
def receive_reading():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid JSON data"
        }), 400

    required_fields = [
        "temperature",
        "humidity",
        "gas",
        "noise"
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

        if not math.isfinite(value):
            return jsonify({
                "error": f"Invalid value: {field}"
            }), 400

        reading[field] = value

    # Use the backend's current time
    reading["timestamp"] = current_timestamp()

    with data_lock:
        readings.append(reading)

        # Keep only the latest 1000 readings
        if len(readings) > 1000:
            del readings[:-1000]

    return jsonify({
        "message": "Reading received successfully",
        "reading": reading
    }), 201


# Send the latest sensor reading to the website
@app.route("/api/latest", methods=["GET"])
def latest_reading():

    with data_lock:

        if not readings:
            return jsonify({
                "temperature": None,
                "humidity": None,
                "gas": None,
                "noise": None,
                "timestamp": current_timestamp()
            })

        return jsonify(readings[-1])


# Send sensor reading history to the website
@app.route("/api/history", methods=["GET"])
def reading_history():

    with data_lock:
        return jsonify({
            "readings": list(readings)
        })


# Health check endpoint
@app.route("/api/health", methods=["GET"])
def health_check():

    return jsonify({
        "status": "online",
        "message": "EcoSense backend is working"
    })


# Start the Flask server
if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
