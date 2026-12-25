"""A web app the dashboard's page may call from the browser."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

DASHBOARD_ORIGINS = ["https://sammy-telematics.surge.sh", "http://localhost:8000"]   # the same two as in infra/main.tf


def web_app(title: str) -> FastAPI:
    app = FastAPI(title=title, version="0.1.0")
    # Before a page sends a sign-in to another site, the browser asks permission with an OPTIONS request (a "preflight").
    # Our routes catch every method, so API Gateway passes that question on, and the app has to answer it.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=DASHBOARD_ORIGINS,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["authorization", "content-type"],
        max_age=3600,
    )
    return app
