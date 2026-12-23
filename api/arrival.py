import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler

API_URL = "http://ws.bus.go.kr/api/rest/arrive/getArrInfoByRoute"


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


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        st_id = (query.get("stId", [""])[0] or "").strip()
        route_id = (query.get("busRouteId", [""])[0] or "").strip()
        order = (query.get("ord", [""])[0] or "").strip()

        if not st_id or not route_id or not order:
            self._send(200, {
                "status": "unavailable",
                "message": "경로 응답에 도착정보 조회용 정류장·노선 정보가 없습니다."
            })
            return

        service_key = (os.environ.get("SEOUL_BUS_API_KEY") or "").strip()
        if not service_key:
            self._send(502, {"status": "error", "message": "서버 인증 설정을 확인할 수 없습니다."})
            return

        params = {
            "stId": st_id,
            "busRouteId": route_id,
            "ord": order,
            "serviceKey": service_key
        }
        url = API_URL + "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "AnsimBus/1.0", "Accept": "application/json, application/xml"}
        )
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                raw = response.read()
            try:
                data = json.loads(raw.decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                data = _xml_value(ET.fromstring(raw))

            code = _find(data, "headerCd")
            if code not in (None, "", "0", 0):
                raise ValueError(str(_find(data, "headerMsg") or "도착정보 조회 오류"))

            first = _find(data, "arrmsg1")
            second = _find(data, "arrmsg2")
            if first is None and second is None:
                self._send(200, {"status": "unavailable", "message": "현재 도착예정 정보가 없습니다."})
            else:
                self._send(200, {
                    "status": "success",
                    "first": str(first or "").strip(),
                    "second": str(second or "").strip()
                })
        except (urllib.error.URLError, ET.ParseError, ValueError) as exc:
            self._send(502, {"status": "error", "message": "실시간 버스 도착정보를 조회하지 못했습니다."})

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
