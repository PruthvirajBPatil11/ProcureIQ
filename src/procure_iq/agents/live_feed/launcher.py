"""Local opt-in launcher: supervise dashboard and one separate polling process."""

import os
from pathlib import Path
import subprocess
import sys
import time

from procure_iq.agents.live_feed.credentials import KEYS


def commands(cities, providers, weather_mode, interval_minutes, port, settings):
    worker = [sys.executable, "-u", "-m", "procure_iq.core.cli", "fetch-live-events",
              "--providers", *providers, "--interval-minutes", str(interval_minutes),
              "--settings", str(settings)]
    for city in cities:
        worker.extend(("--city", city))
    if weather_mode:
        worker.extend(("--weather-mode", weather_mode))
    api = [sys.executable, "-m", "uvicorn", "procure_iq.api.main:app",
           "--host", "127.0.0.1", "--port", str(port), "--no-access-log", "--no-proxy-headers",
           "--limit-concurrency", "16"]
    return api, worker


def stop(process):
    if process.poll() is None:
        try:
            process.terminate()
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def launch(cities, providers, weather_mode, interval_minutes, port, settings, *, secure=False):
    api, worker = commands(cities, providers, weather_mode, interval_minutes, port, settings)
    # The dashboard never receives provider secrets from this launcher.
    api_env = {k: v for k, v in os.environ.items() if k.upper() not in KEYS}
    api_env["PROCURE_IQ_ROOT"] = str(Path.cwd())
    if secure:
        api_env["PROCURE_IQ_AUTH_MODE"] = "required"
    children = []
    print(f"Dashboard: http://127.0.0.1:{port} | provider polling every "
          f"{interval_minutes} minutes | Ctrl+C stops both", flush=True)
    try:
        children.append(subprocess.Popen(api, env=api_env))
        children.append(subprocess.Popen(worker))
        while True:
            for process in children:
                code = process.poll()
                if code is not None:
                    print("Dashboard or live-feed worker stopped; stopping companion process.",
                          file=sys.stderr)
                    return code if code > 0 else 1
            time.sleep(0.5)
    except KeyboardInterrupt:
        return 0
    finally:
        for process in reversed(children):
            stop(process)
