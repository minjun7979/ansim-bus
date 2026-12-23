import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler

API_BASE = "http://ws.bus.go.kr/api/rest/pathinfo"


class SeoulBusApiError(Exception):
    pass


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


def _parse_response(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        try:
            return _xml_to_value(ET.fromstring(raw))
        except ET.ParseError:
            raise SeoulBusApiError("서울시 API 응답을 JSON/XML로 해석할 수 없습니다.")


def _request(operation, params):
    # Vercel 함수가 장시간 멈추지 않도록 짧은 제한시간과 일시 오류 재시도를 사용합니다.
    service_key = (os.environ.get("SEOUL_BUS_API_KEY") or "").strip()
    if not service_key:
        raise SeoulBusApiError("Vercel 환경변수 SEOUL_BUS_API_KEY가 없습니다.")

    query_params = dict(params)
    query_params["serviceKey"] = service_key
    query = urllib.parse.urlencode(query_params)
    url = f"{API_BASE}/{operation}?" + query
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AnsimBus/1.1",
            "Accept": "application/json, application/xml",
            "Connection": "close"
        }
    )

    last_error = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=4.5) as response:
                payload = _parse_response(response.read())

            code = _find_key(payload, "headerCd")
            message = _find_key(payload, "headerMsg")
            if code not in (None, "", "0", 0):
                raise SeoulBusApiError(f"서울시 경로 API 오류({code}): {message or '응답 오류'}")
            return payload

        except urllib.error.HTTPError as exc:
            detail = exc.read(500).decode("utf-8", "replace")
            last_error = SeoulBusApiError(
                f"서울시 경로 API HTTP 오류 {exc.code}: {detail[:180]}"
            )
            # 서버 측 일시 오류(5xx)만 한 번 재시도하고 인증·요청 오류(4xx)는 반복하지 않습니다.
            if not (500 <= exc.code <= 599) or attempt == 1:
                raise last_error
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = SeoulBusApiError(
                f"서울시 경로 API ({operation}) 연결 지연 또는 실패: {getattr(exc, 'reason', str(exc))}"
            )
            if attempt == 1:
                raise last_error

        if attempt == 0:
            import time
            time.sleep(0.25)

    raise last_error or SeoulBusApiError("서울시 경로 API 요청에 실패했습니다.")


def _decode_embedded(value):
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            if text.startswith("<"):
                try:
                    return _xml_to_value(ET.fromstring(text))
                except ET.ParseError:
                    pass
            return text
    return value


def _expand_embedded(value):
    if isinstance(value, list):
        return [_expand_embedded(item) for item in value]
    if isinstance(value, dict):
        expanded = {}
        for key, item in value.items():
            if str(key).lower() in ("pathlist", "datastring") and isinstance(item, str):
                decoded = _decode_embedded(item)
                expanded[key] = _expand_embedded(decoded)
            else:
                expanded[key] = _expand_embedded(item)
        return expanded
    return value


def _extract_path_items(payload):
    for collection_name in ("itemList", "AreaList"):
        collection = _find_key(payload, collection_name)
        if collection is not None:
            decoded = _expand_embedded(_decode_embedded(collection))
            if isinstance(decoded, list):
                return decoded
            if isinstance(decoded, dict):
                data_string = _find_key(decoded, "dataString")
                if data_string is not None:
                    embedded = _expand_embedded(_decode_embedded(data_string))
                    return embedded if isinstance(embedded, list) else [embedded]
                return [decoded]

    data_string = _find_key(payload, "dataString")
    if data_string is not None:
        embedded = _expand_embedded(_decode_embedded(data_string))
        return embedded if isinstance(embedded, list) else [embedded]

    if any(_find_key(payload, key) is not None for key in
           ("pathList", "distance", "routeNm", "routeId", "fname", "tname")):
        return [_expand_embedded(payload)]
    return []


def _find_locations(value, output):
    if isinstance(value, list):
        for item in value:
            _find_locations(item, output)
    elif isinstance(value, dict):
        keys = {str(key).lower() for key in value.keys()}
        if (("poinm" in keys or "poi_nm" in keys) and
                ("gpsx" in keys or "gps_x" in keys) and
                ("gpsy" in keys or "gps_y" in keys)):
            output.append(value)
        for item in value.values():
            _find_locations(item, output)


def _search_location(keyword):
    payload = _request("getLocationInfo", {"stSrch": keyword})
    matches = []
    _find_locations(payload, matches)
    if not matches:
        raise SeoulBusApiError(
            f"'{keyword}'의 장소 좌표를 찾지 못했습니다. 학교·역·건물의 정식 명칭으로 다시 검색해 주세요."
        )

    normalized = keyword.replace(" ", "").lower()

    def score(item):
        name = str(item.get("poiNm") or item.get("poi_nm") or "")
        compact = name.replace(" ", "").lower()
        if compact == normalized:
            return 0
        if normalized in compact:
            return 1
        if compact in normalized:
            return 2
        return 3

    matches.sort(key=score)
    chosen = matches[0]
    name = chosen.get("poiNm") or chosen.get("poi_nm") or keyword
    try:
        longitude = float(chosen.get("gpsX") or chosen.get("gps_x"))
        latitude = float(chosen.get("gpsY") or chosen.get("gps_y"))
    except (TypeError, ValueError):
        raise SeoulBusApiError(f"'{name}' 장소의 좌표가 올바르지 않습니다.")

    return {
        "name": str(name),
        "longitude": longitude,
        "latitude": latitude,
        "address": chosen.get("addr") or chosen.get("address") or ""
    }


def _safe_paths(payload):
    items = _extract_path_items(payload)
    result = []
    for item in items:
        if isinstance(item, dict):
            result.append(item)
        elif isinstance(item, str) and item.strip():
            result.append({"description": item.strip()[:1000]})
    return result


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        params = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        destination_query = (params.get("destination", [""])[0] or "").strip()
        origin_query = (params.get("origin", [""])[0] or "").strip()

        if not destination_query:
            self._send(400, {"status": "error", "message": "도착할 곳을 입력해 주세요."})
            return

        try:
            latitude_text = params.get("lat", [""])[0]
            longitude_text = params.get("lon", [""])[0]

            if latitude_text and longitude_text:
                origin_latitude = float(latitude_text)
                origin_longitude = float(longitude_text)
                if not (33.0 <= origin_latitude <= 39.5 and 124.0 <= origin_longitude <= 132.0):
                    raise ValueError()
                origin = {
                    "name": "현재 위치",
                    "latitude": origin_latitude,
                    "longitude": origin_longitude,
                    "address": ""
                }
            elif origin_query:
                origin = _search_location(origin_query)
            else:
                self._send(400, {
                    "status": "error",
                    "message": "현재 위치를 확인하거나 출발지를 입력해 주세요."
                })
                return

            destination = _search_location(destination_query)

            # 현재 위치가 목적지와 사실상 같은 장소라면 대중교통 경로 API를 호출하지 않습니다.
            # 학교·건물 내부 GPS 오차를 고려해 150m 이내를 같은 장소로 처리합니다.
            from math import radians, sin, cos, sqrt, atan2
            lat1 = radians(origin["latitude"])
            lat2 = radians(destination["latitude"])
            dlat = lat2 - lat1
            dlon = radians(destination["longitude"] - origin["longitude"])
            haversine = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
            same_place_distance = 6371000 * 2 * atan2(sqrt(haversine), sqrt(1 - haversine))
            if same_place_distance <= 150:
                self._send(200, {
                    "status": "success",
                    "same_location": True,
                    "origin": origin,
                    "destination": destination,
                    "direct_routes": [],
                    "transfer_routes": [],
                    "message": "현재 위치가 목적지와 가까워 경로 검색이 필요하지 않습니다."
                })
                return

            coordinates = {
                "startX": str(origin["longitude"]),
                "startY": str(origin["latitude"]),
                "endX": str(destination["longitude"]),
                "endY": str(destination["latitude"])
            }

            direct_payload = None
            transfer_payload = None
            warnings = []
            with ThreadPoolExecutor(max_workers=2) as executor:
                direct_future = executor.submit(_request, "getPathInfoByBus", coordinates)
                transfer_future = executor.submit(_request, "getPathInfoByBusNSub", coordinates)
                try:
                    direct_payload = direct_future.result()
                except Exception as exc:
                    warnings.append(f"버스 직행 조회: {exc}")
                try:
                    transfer_payload = transfer_future.result()
                except Exception as exc:
                    warnings.append(f"환승 조회: {exc}")

            if direct_payload is None and transfer_payload is None:
                raise SeoulBusApiError("경로 조회에 실패했습니다. " + " / ".join(warnings))

            direct_routes = _safe_paths(direct_payload) if direct_payload is not None else []
            transfer_routes = _safe_paths(transfer_payload) if transfer_payload is not None else []

            self._send(200, {
                "status": "success",
                "origin": origin,
                "destination": destination,
                "direct_routes": direct_routes,
                "transfer_routes": transfer_routes,
                "message": "서울시 대중교통 경로 조회 결과입니다.",
                "warnings": warnings
            })
        except SeoulBusApiError as exc:
            self._send(502, {"status": "upstream_error", "message": str(exc)})
        except (TypeError, ValueError):
            self._send(400, {"status": "error", "message": "출발지 좌표가 올바르지 않습니다."})
        except Exception as exc:
            print("routes API error:", repr(exc))
            self._send(500, {"status": "error", "message": "경로 검색 중 서버 내부 오류가 발생했습니다."})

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
