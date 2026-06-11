import os

from dotenv import load_dotenv

from flonetic_server.app import create_app


load_dotenv()

app = create_app()


def main():
    import uvicorn

    host = os.getenv("FLONETIC_HOST", "0.0.0.0")
    port = int(os.getenv("FLONETIC_PORT", "8001"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
