#!/usr/bin/env python3
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="Локальный запуск экономического атласа")
    parser.add_argument("--port", type=int, default=4173, help="Порт сервера, по умолчанию 4173")
    parser.add_argument("--no-build", action="store_true", help="Открыть готовую сборку без Node.js")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Порт должен быть от 1 до 65535")
    if not args.no_build:
        node = shutil.which("node")
        if not node:
            print("Не найден Node.js. Установите его для сборки или запустите "
                  "python3 run.py --no-build для просмотра готовой версии.", file=sys.stderr)
            return 1
        result = subprocess.run([node, "build.mjs"], cwd=ROOT / "site", check=False)
        if result.returncode:
            return result.returncode
    directory = ROOT / "site" / "dist"
    if not (directory / "index.html").is_file():
        print("Готовой сборки нет. Запустите python3 run.py без --no-build.", file=sys.stderr)
        return 1
    handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    except OSError as error:
        print(f"Не удалось запустить сервер: {error}. "
              "Попробуйте другой порт: python3 run.py --port 4174", file=sys.stderr)
        return 1
    print(f"\nАтлас: http://127.0.0.1:{args.port}/", flush=True)
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nСервер остановлен.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
