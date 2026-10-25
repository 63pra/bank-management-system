#!/usr/bin/env python3
"""Entry point:  python run.py"""
import os

from app import create_app
from app.config import Config, ProductionConfig

config = ProductionConfig if os.getenv("FLASK_ENV") == "production" else Config
app = create_app(config)

if __name__ == "__main__":
    app.run(
        host=os.getenv("APP_HOST", "127.0.0.1"),
        port=int(os.getenv("APP_PORT", 5000)),
        debug=os.getenv("FLASK_DEBUG", "0") == "1",
    )
