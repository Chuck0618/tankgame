"""Launch each AI in a separate OS process."""
from __future__ import annotations

import argparse
import signal
import subprocess
import sys
import time


def main() -> None:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    parser = argparse.ArgumentParser(description="Launch independent Tank Arena AI processes")
    parser.add_argument("--server", default="ws://127.0.0.1:8000/ws/ai")
    parser.add_argument("--names", default="GPT,Claude,Gemini,DeepSeek")
    parser.add_argument("--random-moves", action="store_true")
    args = parser.parse_args()
    processes = []
    try:
        for name in args.names.split(","):
            name = name.strip()
            if not name:
                continue
            command = [sys.executable, "-m", "clients.mock", "--server", args.server,
                       "--name", name]
            if args.random_moves:
                command.append("--random-moves")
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
