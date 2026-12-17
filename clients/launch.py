"""Launch each AI in a separate OS process."""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def main() -> None:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    parser = argparse.ArgumentParser(description="Launch independent Tank Arena AI processes")
    parser.add_argument("--server", default="ws://127.0.0.1:8000/ws/ai")
    parser.add_argument("--names")
    args = parser.parse_args()
    names_arg = args.names
    if names_arg is None:
        # Deployment instances keep writable config outside the source tree.
        config_dir = Path(os.environ.get("TANK_CONFIG_DIR", str(Path.cwd() / "config")))
        roster = config_dir / 'roster.json'
        if not roster.exists():
            roster = Path(__file__).resolve().parents[1] / 'config' / 'roster.json'
        try:
            saved = json.loads(roster.read_text()).get('names', [])
            names_arg = ','.join(saved) if saved else 'GPT,Claude,Gemini,DeepSeek,Qwen,Kimi,Grok,Copilot'
        except (OSError, ValueError):
            names_arg = 'GPT,Claude,Gemini,DeepSeek,Qwen,Kimi,Grok,Copilot'
    processes = []
    try:
        for name in names_arg.split(","):
            name = name.strip()
            if not name:
                continue
            command = [sys.executable, "-m", "clients.mock", "--server", args.server,
                       "--name", name]
            processes.append((name, subprocess.Popen(command)))
            print(f"Started {name}: PID {processes[-1][1].pid}")
        while True:
            time.sleep(1)
            for name, process in processes:
                if process.poll() is not None:
                    raise RuntimeError(f"{name} exited with status {process.returncode}")
    except KeyboardInterrupt:
        pass
    finally:
        for _name, process in processes:
            if process.poll() is None:
                process.terminate()
        for _name, process in processes:
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    main()
