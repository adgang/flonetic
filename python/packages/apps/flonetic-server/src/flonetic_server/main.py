import os
import logging

from dotenv import find_dotenv, load_dotenv


logger = logging.getLogger("flonetic.server")


def load_environment() -> None:
    load_dotenv(find_dotenv(".env", usecwd=True), override=False)

    environment = os.getenv("FLONETIC_ENV", "development").strip()
    if environment:
        # Keep explicit environment variables in the shell as the source of truth
        # so local overrides (for example when switching ports) are never lost.
        load_dotenv(find_dotenv(f".env.{environment}", usecwd=True), override=False)


load_environment()

from flonetic_server.app import create_app  # noqa: E402
from flonetic_server.vertex_ai import initialize_vertex_ai  # noqa: E402


try:
    initialize_vertex_ai()
except Exception as e:
    logger.warning("Vertex AI SDK initialization skipped: %s", e)

app = create_app()


def main():
    import uvicorn

    host = os.getenv("FLONETIC_HOST", "0.0.0.0")
    port = int(os.getenv("FLONETIC_PORT", "8001"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
