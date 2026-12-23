import csv
import json
import math
import os
from http.server import BaseHTTPRequestHandler
from functools import lru_cache

# 서울시 정류장 CSV의 경도/위도와 GPS 위치 사이의 거리를 계산합니다.
CSV_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "정류장 정보.csv")


def _clean(value):
    return (value or "").replace("\ufeff", "").strip()


def _distance_m(lat1, lon1, lat2, lon2):
    radius = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


@lru_cache(maxsize=1)
def _load_stops():
    if not os.path.isfile(CSV_PATH):
        raise RuntimeError("정류장 정보.csv 파일을 찾을 수 없습니다.")

    stops = []
    with open(CSV_PATH, "r", encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file)
        header = next(reader, None)
        if not header:
            raise RuntimeError("정류장 CSV 파일이 비어 있습니다.")

        # CSV 컬럼 순서: 정류장ID, 정류장명, ..., 정류장번호, ..., 좌표X, 좌표Y, ..., 정류장지역유형
        for row in reader:
            if len(row) < 18:
                continue
            try:
                region_type = _clean(row[17])
                active = _clean(row[15])
                if region_type != "0" or active != "1":
                    continue

                longitude = float(_clean(row[10]))
                latitude = float(_clean(row[11]))
                name = _clean(row[1])
                if not name or not (33 <= latitude <= 39.5 and 124 <= longitude <= 132):
                    continue

                stops.append({
                    "name": name,
                    "ars_id": _clean(row[3]),
                    "station_id": _clean(row[0]),
                    "latitude": latitude,
                    "longitude": longitude
                })
            except (ValueError, IndexError):
                continue

    if not stops:
        raise RuntimeError("CSV에서 서울시 이용 가능 정류장을 찾지 못했습니다.")
    return stops


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        params = __import__("urllib.parse", fromlist=["parse_qs", "urlparse"])
        query = params.parse_qs(params.urlparse(self.path).query)
        try:
            latitude = float(query.get("lat", [""])[0])
            longitude = float(query.get("lon", [""])[0])
        except (TypeError, ValueError, IndexError):
            self._send(400, {"status": "error", "message": "GPS 좌표(lat, lon)가 올바르지 않습니다."})
            return

        if not (33.0 <= latitude <= 39.5 and 124.0 <= longitude <= 132.0):
            self._send(400, {"status": "error", "message": "대한민국 범위 안의 위치만 조회할 수 있습니다."})
            return

        try:
            nearby = []
            for stop in _load_stops():
                distance = _distance_m(latitude, longitude, stop["latitude"], stop["longitude"])
                if distance <= 700:
                    nearby.append({
                        **stop,
                        "distance": round(distance)
                    })

            nearby.sort(key=lambda item: item["distance"])
            nearby = nearby[:8]
            self._send(200, {
                "status": "success",
                "message": f"주변 정류장 {len(nearby)}곳을 찾았습니다.",
                "stops": nearby,
                "source": "서울시 정류장 정보 CSV"
            })
        except Exception as exc:
            print("stops API error:", repr(exc))
            self._send(500, {"status": "error", "message": str(exc)})

    def do_OPTIONS(self):
        self._send(204, {})

    def _send(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "public, max-age=300")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)
