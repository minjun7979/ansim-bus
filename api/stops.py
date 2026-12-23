import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler
from pyproj import Transformer

# 서울시 버스 API는 GPS(WGS84)가 아닌 TM 좌표를 받습니다.
# 서울 지역 좌표를 EPSG:2097(TM 중부)로 변환합니다.
_to_tm = Transformer.from_crs("EPSG:4326", "EPSG:2097", always_xy=True)

class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        try:
            lat = float(params.get("lat", [""])[0])
            lon = float(params.get("lon", [""])[0])
        except (TypeError, ValueError, IndexError):
            self._send(400, {"status": "error", "message": "GPS 좌표(lat, lon)가 올바르지 않습니다."})
            return

        if not (33.0 <= lat <= 39.5 and 124.0 <= lon <= 132.0):
            self._send(400, {"status": "error", "message": "대한민국 범위 안의 위치만 조회할 수 있습니다."})
            return

        api_key = os.environ.get("SEOUL_BUS_API_KEY")
        if not api_key:
            self._send(503, {
                "status": "missing_api_key",
                "message": "Vercel 환경변수 SEOUL_BUS_API_KEY가 설정되지 않았습니다."
            })
            return

        try:
            tm_x, tm_y = _to_tm.transform(lon, lat)
            query = urllib.parse.urlencode({
                "ServiceKey": api_key,
                "tmX": f"{tm_x:.2f}",
                "tmY": f"{tm_y:.2f}",
                "radius": "500"
            })
            url = "http://ws.bus.go.kr/api/rest/stationinfo/getStationByPos?" + query
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "AnsimBus/1.0", "Accept": "application/xml"}
            )
            with urllib.request.urlopen(request, timeout=12) as response:
                xml_data = response.read()

            root = ET.fromstring(xml_data)
            header = root.find(".//msgHeader")
            result_code = header.findtext("headerCd") if header is not None else None
            result_msg = header.findtext("headerMsg") if header is not None else None

            if result_code not in (None, "0"):
                self._send(502, {
                    "status": "upstream_error",
                    "message": "서울시 버스 API가 오류를 반환했습니다.",
                    "provider_code": result_code,
                    "provider_message": result_msg
                })
                return

            stops = []
            for item in root.findall(".//itemList"):
                stops.append({
                    "name": item.findtext("stationNm"),
                    "ars_id": item.findtext("arsId"),
                    "station_id": item.findtext("stId"),
                    "distance": item.findtext(" dist") or item.findtext("dist"),
                    "latitude": item.findtext("gpsY"),
                    "longitude": item.findtext("gpsX")
                })

            self._send(200, {
                "status": "success",
                "message": f"주변 정류소 {len(stops)}곳을 찾았습니다.",
                "stops": stops
            })
        except urllib.error.HTTPError as exc:
            self._send(502, {"status": "upstream_error", "message": f"서울시 API HTTP 오류: {exc.code}"})
        except urllib.error.URLError:
            self._send(502, {"status": "upstream_error", "message": "서울시 버스 API 서버에 연결하지 못했습니다."})
        except Exception as exc:
            print("stops API error:", repr(exc))
            self._send(500, {"status": "error", "message": "정류소 조회 중 서버 내부 오류가 발생했습니다."})

    def do_OPTIONS(self):
        self._send(204, {})

    def _send(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)
