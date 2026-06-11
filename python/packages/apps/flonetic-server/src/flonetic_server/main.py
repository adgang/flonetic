import os

from dotenv import find_dotenv, load_dotenv


def load_environment() -> None:
    load_dotenv(find_dotenv(".env", usecwd=True), override=False)

    environment = os.getenv("FLONETIC_ENV", "development").strip()
    if environment:
        load_dotenv(find_dotenv(f".env.{environment}", usecwd=True), override=True)


load_environment()

from flonetic_server.app import create_app  # noqa: E402

app = create_app()


def main():
    import uvicorn

    host = os.getenv("FLONETIC_HOST", "0.0.0.0")
    port = int(os.getenv("FLONETIC_PORT", "8001"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
