run:
    uv run python main.py

debug:
    DEBUG=1 uv run watchmedo auto-restart --patterns='*.py' --directory=. --debug-force-polling --signal=SIGTERM -- python main.py

dummy-server:
    uv run python dummy_ampi_server.py

dummy-server-debug:
    uv run uvicorn dummy_ampi_server:app --host 0.0.0.0 --port 8000 --reload

gen-example:
    uv run python settings.py --gen-example
    sed 's/=.*/=XXXXXXXXX/' .env > .env.example
    echo "Generated .env.example"
