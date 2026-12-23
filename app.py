
from flask import Flask, request, jsonify
from flask_cors import CORS
from datetime import datetime, timezone
from threading import Lock
import math

app = Flask(__name__)
CORS(app)

# Existing sensor reading storage
readings = []

# New intervention storage
interventions = []

data_lock = Lock()


def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


# Get the latest sensor reading safely
def get_latest_reading():

    with data_lock:
        if not readings:
            return None

        return dict(readings[-1])


# Backend home
@app.route("/", methods=["GET"])
def home():

    return jsonify({
        "message": "EcoSense Backend is running!",
        "status": "online"
    })


# Receive ESP32 sensor readings
@app.route("/api/readings", methods=["POST"])
def receive_reading():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON data"}), 400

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

    reading["timestamp"] = current_timestamp()

    with data_lock:
        readings.append(reading)

        if len(readings) > 1000:
            del readings[:-1000]

    return jsonify({
        "message": "Reading received successfully",
        "reading": reading
    }), 201


# Latest sensor reading
@app.route("/api/latest", methods=["GET"])
def latest_reading():

    latest = get_latest_reading()

    if latest is None:
        return jsonify({
            "temperature": None,
            "humidity": None,
            "gas": None,
            "noise": None,
            "timestamp": current_timestamp()
        })

    return jsonify(latest)


# Sensor reading history
@app.route("/api/history", methods=["GET"])
def reading_history():

    with data_lock:
        return jsonify({
            "readings": list(readings)
        })


# Health check
@app.route("/api/health", methods=["GET"])
def health_check():

    return jsonify({
        "status": "online",
        "message": "EcoSense backend is working"
    })


# ======================================
# NEW FEATURE: START INTERVENTION
# ======================================

@app.route("/api/intervention/start", methods=["POST"])
def start_intervention():

    data = request.get_json(silent=True) or {}

    intervention_type = data.get("type")

    if not isinstance(intervention_type, str) or not intervention_type.strip():
        return jsonify({
            "error": "Please provide an intervention type"
        }), 400

    if len(intervention_type.strip()) > 100:
        return jsonify({
            "error": "Intervention type is too long"
        }), 400

    latest = get_latest_reading()

    if latest is None:
        return jsonify({
            "error": "No sensor readings available yet"
        }), 400

    with data_lock:

        active = any(
            item["status"] == "active"
            for item in interventions
        )

        if active:
            return jsonify({
                "error": "An intervention is already active"
            }), 409

        intervention = {
            "id": f"INT-{len(interventions) + 1:03d}",
            "type": intervention_type.strip(),
            "start_time": current_timestamp(),
            "before_gas": latest["gas"],
            "before_temperature": latest["temperature"],
            "before_humidity": latest["humidity"],
            "before_noise": latest["noise"],
            "status": "active"
        }

        interventions.append(intervention)

    return jsonify({
        "message": "Intervention started successfully",
        "intervention": intervention
    }), 201


# ======================================
# NEW FEATURE: COMPLETE INTERVENTION
# ======================================

@app.route("/api/intervention/complete", methods=["POST"])
def complete_intervention():

    latest = get_latest_reading()

    if latest is None:
        return jsonify({
            "error": "No sensor readings available"
        }), 400

    with data_lock:

        active = next(
            (
                item for item in interventions
                if item["status"] == "active"
            ),
            None
        )

        if active is None:
            return jsonify({
                "error": "No active intervention found"
            }), 404

        before = active["before_gas"]
        after = latest["gas"]

        if before > 0:
            reduction = ((before - after) / before) * 100
        else:
            reduction = None

        active["after_gas"] = after
        active["after_temperature"] = latest["temperature"]
        active["after_humidity"] = latest["humidity"]
        active["after_noise"] = latest["noise"]
        active["end_time"] = current_timestamp()
        active["status"] = "completed"
        active["reduction_percentage"] = (
            round(reduction, 2)
            if reduction is not None else None
        )

        if reduction is None:
            result = "Unable to calculate"
        elif reduction >= 10:
            result = "Sensor response decreased"
        elif reduction >= 0:
            result = "Small decrease in sensor response"
        else:
            result = "Sensor response increased"

        active["result"] = result

        completed = dict(active)

    return jsonify({
        "message": "Intervention completed successfully",
        "intervention": completed
    }), 200


# ======================================
# NEW FEATURE: INTERVENTION HISTORY
# ======================================

@app.route("/api/intervention/history", methods=["GET"])
def intervention_history():

    with data_lock:
        return jsonify({
            "interventions": list(interventions)
        })


# Start server
if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
