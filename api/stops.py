import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler
from pyproj import Transformer

# GPS(WGS84) 좌표를 서울시 정류소 API의 TM 좌표로 변환합니다.
_to_tm = Transformer.from_crs("EPSG:4326", "EPSG:2097", always_xy=True)


def _xml_to_value(element):
    children = list(element)
    if not children:
        return (element.text or "").strip()
    result = {}
    for child in children:
        value = _xml_to_value(child)
        if child.tag in result:
            if not isinstance(result[child.tag], list):
                result[child.tag] = [result[child.tag]]
            result[child.tag].append(value)
        else:
            result[child.tag] = value
    return result


def _find_key(value, wanted):
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() == wanted.lower():
                return item
        for item in value.values():
            found = _find_key(item, wanted)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_key(item, wanted)
            if found is not None:
                return found
    return None


def _call_seoul_api(tm_x, tm_y):
    service_key = (os.environ.get("SEOUL_BUS_API_KEY") or "").strip()
    if not service_key:
        raise RuntimeError("Vercel 환경변수 SEOUL_BUS_API_KEY가 없습니다.")
    query = urllib.parse.urlencode({
        "ServiceKey": service_key,
        "tmX": f"{tm_x:.2f}",
        "tmY": f"{tm_y:.2f}",
        "radius": "500"
    })
    url = "http://ws.bus.go.kr/api/rest/stationinfo/getStationByPos?" + query
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "AnsimBus/1.0", "Accept": "application/xml, text/xml"}
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        raw = response.read()

    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _xml_to_value(ET.fromstring(raw))


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        params = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        try:
            latitude = float(params.get("lat", [""])[0])
            longitude = float(params.get("lon", [""])[0])
        except (TypeError, ValueError, IndexError):
            self._send(400, {"status": "error", "message": "GPS 좌표(lat, lon)가 올바르지 않습니다."})
            return

        if not (33.0 <= latitude <= 39.5 and 124.0 <= longitude <= 132.0):
            self._send(400, {"status": "error", "message": "대한민국 범위 안의 위치만 조회할 수 있습니다."})
            return

        try:
            tm_x, tm_y = _to_tm.transform(longitude, latitude)
            payload = _call_seoul_api(tm_x, tm_y)
            raw_items = _find_key(payload, "stationList")
            if raw_items is None:
                raw_items = _find_key(payload, "itemList")
            if isinstance(raw_items, dict):
                raw_items = [raw_items]
            elif not isinstance(raw_items, list):
                raw_items = []

            stops = []
            for item in raw_items:
                if not isinstance(item, dict):
                    continue
                stops.append({
                    "name": item.get("stationNm") or item.get("stNm"),
                    "ars_id": item.get("arsId"),
                    "station_id": item.get("stationId") or item.get("stId"),
                    "distance": item.get("dist"),
                    "latitude": item.get("gpsY"),
                    "longitude": item.get("gpsX")
                })

            self._send(200, {
                "status": "success",
                "message": f"주변 정류장 {len(stops)}곳을 찾았습니다.",
                "stops": stops
            })
        except urllib.error.HTTPError as exc:
            detail = exc.read(500).decode("utf-8", "replace")
            self._send(502, {"status": "upstream_error", "message": f"서울시 정류소 API HTTP 오류 {exc.code}: {detail[:180]}"})
        except urllib.error.URLError:
            self._send(502, {"status": "upstream_error", "message": "서울시 정류소 API 서버에 연결하지 못했습니다."})
        except Exception as exc:
            print("stops API error:", repr(exc))
            self._send(502, {"status": "upstream_error", "message": str(exc)})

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
