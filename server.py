from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from pathlib import Path
import json
import os

BASE_DIR = Path(__file__).resolve().parent

class BusAPIHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/health":
            self.send_json({"status": "success", "message": "안심버스 서버가 정상 작동 중입니다."})
            return

        if parsed.path == "/api/stops":
            params = parse_qs(parsed.query)
            try:
                latitude = float(params["lat"][0])
                longitude = float(params["lon"][0])
            except (KeyError, ValueError, IndexError):
                self.send_json({"status": "error", "message": "GPS 좌표가 올바르지 않습니다."}, 400)
                return

            self.send_json({
                "status": "waiting_for_api_key",
                "message": "GPS 좌표를 받았습니다. 실제 정류장 검색에는 서울시 버스 API 인증키가 필요합니다.",
                "latitude": latitude,
                "longitude": longitude,
                "stops": []
            })
            return

        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        print("[요청]", format % args)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), BusAPIHandler)
    print(f"안심버스 서버 실행 중 (포트: {port})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("서버를 종료합니다.")
        server.server_close()
