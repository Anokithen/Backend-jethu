from flask import jsonify


def api_info():
    return jsonify({"name": "Jethu Fashion API", "version": "v1", "status": "ok"}), 200

