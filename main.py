import os
from dotenv import load_dotenv
load_dotenv()
from flask import Flask, jsonify, request
from application.security import MAX_API_BODY_BYTES
from services.weather_service import weather_service
from services.memory_monitor import memory_monitor
import routes.api_routes as api_routes
import routes.web_routes as web_routes

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_API_BODY_BYTES

@app.errorhandler(413)
def request_too_large(error):
    if request.path.startswith("/api/"):
        return jsonify({"status": "error", "message": "Request body is too large."}), 413
    return "Request body is too large.", 413


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    return response

app.add_url_rule("/api/health", "health", api_routes.health, methods=["GET"])
app.add_url_rule("/api/airports/<icao>/approaches/", "airports", api_routes.get_airport_approach, methods=["GET"])
app.add_url_rule("/api/atis-preview/", "atis_preview", api_routes.get_atis_preview, methods=["GET"])
app.add_url_rule("/api/airports/<icao>/active-atis/", "active_atis", api_routes.set_active_atis_configuration, methods=["POST"])
app.add_url_rule("/api/airports/<icao>/active-atis/", "clear_active_atis", api_routes.clear_active_atis_configuration, methods=["DELETE"])
app.add_url_rule("/api/airports/<icao>/control/", "acquire_airport_control", api_routes.acquire_airport_control, methods=["POST"], strict_slashes=False)
app.add_url_rule("/api/airports/<icao>/control/", "release_airport_control", api_routes.release_airport_control, methods=["DELETE"], strict_slashes=False)
app.add_url_rule("/api/airports/<icao>/control/heartbeat/", "heartbeat_airport_control", api_routes.heartbeat_airport_control, methods=["POST"], strict_slashes=False)
app.add_url_rule("/", "atis", web_routes.get_atis, methods=["GET"])
app.add_url_rule("/generate", "generate", web_routes.generate_link, methods=["GET"])

if os.getenv("DISABLE_BACKGROUND_WEATHER") != "1":
    if os.getenv("DISABLE_MEMORY_MONITOR", "0") != "1":
        memory_monitor.start()
    weather_service.start()


if __name__ == "__main__":
    try:
        app.run(
            host=os.getenv("HOST", "127.0.0.1" if os.getenv("ALLOW_DIRECT_API") == "1" else "0.0.0.0"),
            port=int(os.getenv("PORT", "25436")),
            debug=False,
            use_reloader=False,
        )
    finally:
        weather_service.stop()
        memory_monitor.stop()
