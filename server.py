import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import os  # для многопоточки
import threading


read_lock = threading.Lock()
data_cache = {"key": None, "records": None}  # чтобы один раз данные читать а не много


def read_data(path):
    statistics = path.stat()  # передаём метаданные файла
    key = (statistics.st_mtime_ns, statistics.st_size)  # берем время последнего изменения и размер

    with read_lock:  # идём в лок
        if data_cache["key"] == key:  # возвращаем список с кжшами
            return data_cache["records"]

    with path.open(encoding="utf-8") as source:  # читаем вне лока чтобы не блокировать другие потоки + так быстрее
        records = [json.loads(line) for line in source]

    with read_lock:  # резы пишем под локом потому что потоки могут одновременно читать дикт
        data_cache["key"] = key
        data_cache["records"] = records
    return records


def search(path, query):
    records = read_data(path)  # каждый раз файл ЗАНОВО открывали, загружали, ДОЛГОО
    lower_query = query.lower()  # для каждого запроса query постоянно в нижний переводили заново, ДОЛГОО
    matches = []

    for record in records:
        if lower_query in record["title"].lower():  # чуть быстрее тк заранее нижний query
            matches.append(record)

    matches.sort(key=lambda record: (-record["score"], record["id"]))
    return {"total": len(matches), "items": matches[:10]}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    timeout = 5

    def reply(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/search":
            self.reply(404, {"error": "not found"})
            return
        params = parse_qs(url.query, keep_blank_values=True)
        queries = params.get("q", [])
        if set(params) != {"q"} or len(queries) != 1 or not 1 <= len(queries[0]) <= 64:
            self.reply(400, {"error": "expected one q, 1..64 characters"})
            return
        try:
            result = search(self.server.data_path, queries[0])
        except (OSError, ValueError, KeyError, TypeError):
            self.reply(500, {"error": "cannot read catalog"})
            return
        self.reply(200, result)


def main():
    parser = argparse.ArgumentParser(description="Single-threaded catalog search")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--data", type=Path, default=Path("data/catalog.jsonl"))
    args = parser.parse_args()
    if not args.data.is_file():
        parser.error(f"catalog does not exist: {args.data}")
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:  # один поток всего был
        server.data_path = args.data
        print(f"listening on http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()