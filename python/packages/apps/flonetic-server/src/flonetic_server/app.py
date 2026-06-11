import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from flonetic_server.routes import agent, fivetran, owner, state


def create_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO)

    app = FastAPI(title="Flonetic Agent Server")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(owner.router)
    app.include_router(state.router)
    app.include_router(fivetran.router)
    app.include_router(agent.router)
    return app
