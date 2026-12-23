import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler

API_BASE = "http://ws.bus.go.kr/api/rest"
ARRIVAL_URL = API_BASE + "/arrive/getArrInfoByRoute"
ROUTE_LIST_URL = API_BASE + "/busRouteInfo/getBusRouteList"
ROUTE_STOPS_URL = API_BASE + "/busRouteInfo/getStaionByRoute"


def _xml_value(element):
    children = list(element)
    if not children:
        return (element.text or "").strip()
    result = {}
    for child in children:
        value = _xml_value(child)
        if child.tag in result:
            if not isinstance(result[child.tag], list):
                result[child.tag] = [result[child.tag]]
            result[child.tag].append(value)
        else:
            result[child.tag] = value
    return result


def _parse(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _xml_value(ET.fromstring(raw))


def _find(value, key):
    if isinstance(value, dict):
        for name, item in value.items():
            if str(name).lower() == key.lower():
                return item
        for item in value.values():
            found = _find(item, key)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find(item, key)
            if found is not None:
                return found
    return None


def _records(value, required):
    found = []
    if isinstance(value, dict):
        keys = {str(key).lower() for key in value}
        if all(key.lower() in keys for key in required):
            found.append(value)
        for item in value.values():
            found.extend(_records(item, required))
    elif isinstance(value, list):
        for item in value:
            found.extend(_records(item, required))
    return found


def _api_get(url, params, service_key):
    query = dict(params)
    query["serviceKey"] = service_key
    request = urllib.request.Request(
        url + "?" + urllib.parse.urlencode(query),
        headers={
            "User-Agent": "AnsimBus/1.2",
            "Accept": "application/json, application/xml",
            "Connection": "close"
        }
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        payload = _parse(response.read())

    code = _find(payload, "headerCd")
    if code not in (None, "", "0", 0):
        message = _find(payload, "headerMsg") or "서울시 버스정보 API 응답 오류"
        raise ValueError(str(message))
    return payload


def _normal(value):
    text = str(value or "").replace("번", "").lower()
    return re.sub(r"[^0-9a-z가-힣]", "", text)


def _resolve_boarding(route_name, station_name, service_key):
    # 1) 버스 번호로 노선 ID를 조회합니다.
    route_payload = _api_get(ROUTE_LIST_URL, {"strSrch": route_name}, service_key)
    routes = _records(route_payload, ("busRouteId", "busRouteNm"))
    wanted_route = _normal(route_name)
    exact_routes = [
        item for item in routes
        if _normal(item.get("busRouteNm")) == wanted_route
    ]
    if not exact_routes:
        # 이름이 정확히 일치하지 않으면 유사 후보 중 하나일 때만 선택합니다.
        similar = [
            item for item in routes
            if wanted_route and (
                wanted_route in _normal(item.get("busRouteNm")) or
                _normal(item.get("busRouteNm")) in wanted_route
            )
        ]
        if len(similar) == 1:
            exact_routes = similar

    if len(exact_routes) != 1:
        raise LookupError("버스 노선을 하나로 특정하지 못했습니다.")

    bus_route_id = str(exact_routes[0].get("busRouteId") or "").strip()
    if not bus_route_id:
        raise LookupError("노선 ID를 찾지 못했습니다.")

    # 2) 해당 노선의 정류장 목록에서 탑승 정류장과 순번을 찾습니다.
    stop_payload = _api_get(ROUTE_STOPS_URL, {"busRouteId": bus_route_id}, service_key)
    stops = _records(stop_payload, ("station", "stationNm", "seq"))
    wanted_stop = _normal(station_name)
    exact_stops = [
        item for item in stops
        if _normal(item.get("stationNm")) == wanted_stop
    ]
    if not exact_stops:
        partial_stops = [
            item for item in stops
            if wanted_stop and (
                wanted_stop in _normal(item.get("stationNm")) or
                _normal(item.get("stationNm")) in wanted_stop
            )
        ]
        if len(partial_stops) == 1:
            exact_stops = partial_stops

    if len(exact_stops) != 1:
        raise LookupError("해당 노선에서 탑승 정류장을 정확히 찾지 못했습니다.")

    stop = exact_stops[0]
    return {
        "stId": str(stop.get("station") or "").strip(),
        "busRouteId": bus_route_id,
        "ord": str(stop.get("seq") or "").strip()
    }


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        st_id = (query.get("stId", [""])[0] or "").strip()
        route_id = (query.get("busRouteId", [""])[0] or "").strip()
        order = (query.get("ord", [""])[0] or "").strip()
        route_name = (query.get("routeName", [""])[0] or "").strip()
        station_name = (query.get("stationName", [""])[0] or "").strip()

        service_key = (os.environ.get("SEOUL_BUS_API_KEY") or "").strip()
        if not service_key:
            self._send(502, {"status": "error", "message": "서버 인증 설정을 확인할 수 없습니다."})
            return

        try:
            # 경로 응답에 ID가 있으면 그대로 사용하고, 없으면 노선번호+정류장명으로 찾아냅니다.
            if not (st_id and route_id and order):
                if not route_name or not station_name:
                    self._send(200, {
                        "status": "unavailable",
                        "message": "노선 번호 또는 탑승 정류장 이름이 경로 응답에 없습니다."
                    })
                    return
                resolved = _resolve_boarding(route_name, station_name, service_key)
                st_id = resolved["stId"]
                route_id = resolved["busRouteId"]
                order = resolved["ord"]

            if not st_id or not route_id or not order:
                raise LookupError("실시간 도착정보 조회용 정류장 정보가 부족합니다.")

            payload = _api_get(ARRIVAL_URL, {
                "stId": st_id,
                "busRouteId": route_id,
                "ord": order
            }, service_key)

            first = _find(payload, "arrmsg1")
            second = _find(payload, "arrmsg2")
            if first is None and second is None:
                self._send(200, {
                    "status": "unavailable",
                    "message": "현재 도착예정 정보가 없습니다."
                })
            else:
                self._send(200, {
                    "status": "success",
                    "first": str(first or "").strip(),
                    "second": str(second or "").strip()
                })
        except LookupError as exc:
            self._send(200, {"status": "unavailable", "message": str(exc)})
        except (urllib.error.URLError, ET.ParseError, ValueError, TimeoutError) as exc:
            print("arrival API error:", repr(exc))
            self._send(502, {
                "status": "error",
                "message": "서울시 실시간 도착정보 조회에 실패했습니다."
            })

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
