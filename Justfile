run:
    uv run python main.py

debug:
    DEBUG=1 uv run watchmedo auto-restart --patterns='*.py' --directory=. --debug-force-polling --signal=SIGTERM -- python main.py

dummy-server:
    uv run python dummy_ampi_server.py

gen-example:
    uv run python settings.py --gen-example
    sed 's/=.*/=XXXXXXXXX/' .env > .env.example
    echo "Generated .env.example"
