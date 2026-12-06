run:
    uv run python main.py

debug:
    DEBUG=1 uv run watchmedo auto-restart --patterns='*.py' --directory=. --debug-force-polling --signal=SIGTERM -- python main.py
