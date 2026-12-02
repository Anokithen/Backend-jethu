import os

from app import create_app, initialize_database

app = create_app()

if __name__ == "__main__":
    initialize_database(app)
    app.run(
        debug=os.getenv("FLASK_DEBUG", "false").lower() == "true",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
    )
