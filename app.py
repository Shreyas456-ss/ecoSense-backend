
import os
import json
import math

from flask import Flask, request, jsonify
from flask_cors import CORS
from datetime import datetime, timezone
from threading import Lock
from dotenv import load_dotenv
from google import genai

load_dotenv()

app = Flask(__name__)
CORS(app)

# Gemini configuration
api_key = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key) if api_key else None

MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Sensor and intervention storage
readings = []
interventions = []
data_lock = Lock()


def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


def get_latest_reading():
    with data_lock:
        if not readings:
            return None
        return dict(readings[-1])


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

    required_fields = ["temperature", "humidity", "gas", "noise"]
    reading = {}

    for field in required_fields:
        value = data.get(field)

        if value is None:
            return jsonify({"error": f"Missing value: {field}"}), 400

        try:
            value = float(value)
        except (ValueError, TypeError):
            return jsonify({"error": f"Invalid value: {field}"}), 400

        if not math.isfinite(value):
            return jsonify({"error": f"Invalid value: {field}"}), 400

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


# Sensor history
@app.route("/api/history", methods=["GET"])
def reading_history():
    with data_lock:
        return jsonify({"readings": list(readings)})


# Health check
@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify({
        "status": "online",
        "message": "EcoSense backend is working",
        "gemini": "Configured" if client else "API key missing"
    })


# Start intervention
@app.route("/api/intervention/start", methods=["POST"])
def start_intervention():
    data = request.get_json(silent=True) or {}
    intervention_type = data.get("type")

    if not isinstance(intervention_type, str) or not intervention_type.strip():
        return jsonify({"error": "Please provide an intervention type"}), 400

    if len(intervention_type.strip()) > 100:
        return jsonify({"error": "Intervention type is too long"}), 400

    latest = get_latest_reading()

    if latest is None:
        return jsonify({"error": "No sensor readings available yet"}), 400

    with data_lock:
        if any(item["status"] == "active" for item in interventions):
            return jsonify({"error": "An intervention is already active"}), 409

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


# Complete intervention
@app.route("/api/intervention/complete", methods=["POST"])
def complete_intervention():
    latest = get_latest_reading()

    if latest is None:
        return jsonify({"error": "No sensor readings available"}), 400

    with data_lock:
        active = next(
            (item for item in interventions if item["status"] == "active"),
            None
        )

        if active is None:
            return jsonify({"error": "No active intervention found"}), 404

        before = active["before_gas"]
        after = latest["gas"]

        reduction = ((before - after) / before) * 100 if before > 0 else None

        active["after_gas"] = after
        active["after_temperature"] = latest["temperature"]
        active["after_humidity"] = latest["humidity"]
        active["after_noise"] = latest["noise"]
        active["end_time"] = current_timestamp()
        active["status"] = "completed"
        active["reduction_percentage"] = round(reduction, 2) if reduction is not None else None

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


# Intervention history
@app.route("/api/intervention/history", methods=["GET"])
def intervention_history():
    with data_lock:
        return jsonify({"interventions": list(interventions)})


# ======================================
# GEMINI AI INSIGHTS
# ======================================

@app.route("/api/insights", methods=["POST", "OPTIONS"])
def generate_insights():

    if request.method == "OPTIONS":
        return "", 204

    if client is None:
        return jsonify({
            "success": False,
            "error": "Gemini API key is not configured on the backend."
        }), 503

    try:
        payload = request.get_json(silent=True)

        if not isinstance(payload, dict):
            return jsonify({"error": "Invalid JSON input"}), 400

        # VAYU sends sensorData, history and localEvents
        sensor = payload.get("sensorData", payload)

        if not isinstance(sensor, dict):
            return jsonify({"error": "Invalid sensor data"}), 400

        history = payload.get("history", [])
        local_events = payload.get("localEvents", [])

        if isinstance(history, dict):
            history = history.get("readings", [])

        if not isinstance(history, list):
            history = []

        if not isinstance(local_events, list):
            local_events = []

        sensor_data = {
            "temperature": sensor.get("temperature"),
            "humidity": sensor.get("humidity"),
            "gas": sensor.get("gas", sensor.get("airQuality")),
            "noise": sensor.get("noise", sensor.get("sound")),
            "baseline": sensor.get("baseline"),
            "eventActive": sensor.get("eventActive"),
            "eventStatus": sensor.get("eventStatus"),
            "eventID": sensor.get("eventID"),
            "eventMagnitude": sensor.get("eventMagnitude"),
            "eventDuration": sensor.get("eventDuration"),
            "recoveryTime": sensor.get("recoveryTime"),
            "eventContext": sensor.get("eventContext"),
            "eventHistory": local_events[-10:]
        }

        prompt = f"""
You are an environmental monitoring assistant.

Analyse this prototype sensor data:

{json.dumps(sensor_data, indent=2)}

Recent sensor history:
{json.dumps(history[-5:], indent=2)}

Give EXACTLY these five short insights.
Use plain text only.

1. CURRENT CONDITIONS:
Summarise temperature, humidity and sensor readings.

2. AIR QUALITY TREND:
Compare the MQ-135 raw ADC reading with its baseline.
Never call it AQI or ppm.

3. POLLUTION EVENTS:
Mention the latest event status and one event-history pattern.
Do not call every detected event a confirmed pollution incident.

4. POSSIBLE EXPLANATION:
Give one cautious possible explanation if supported.
Clearly state when the cause is unknown.

5. RECOMMENDED ACTION:
Give one or two short, practical and safe actions.

LIMITATIONS:
- MQ-135 readings are raw ADC values, not AQI or ppm.
- KY-038 readings are not decibels.
- Do not identify specific gases or pollutants.
- DHT11 measures temperature and relative humidity.
- Do not diagnose health conditions.
- Do not invent readings or event details.
- Never recommend deliberately creating smoke or pollution.
- Keep the answer under 150 words.
"""

        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=prompt
        )

        if not response.text:
            raise ValueError("Gemini returned an empty response")

        return jsonify({
            "success": True,
            "source": "Gemini Generative AI",
            "insights": response.text
        })

    except Exception as e:
        print("Gemini error:", str(e))

        return jsonify({
            "success": False,
            "error": "Unable to generate AI insights. Check backend logs."
        }), 500


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
