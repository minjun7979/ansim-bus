'use strict';

const form = document.querySelector('#route-form');
const originInput = document.querySelector('#origin');
const destinationInput = document.querySelector('#destination');
const locationButton = document.querySelector('#location-button');
const locationStatus = document.querySelector('#location-status');
const nearbyStops = document.querySelector('#nearby-stops');
const errorMessage = document.querySelector('#form-error');
const emptyState = document.querySelector('#empty-state');
const routeResults = document.querySelector('#route-results');
const resultSummary = document.querySelector('#result-summary');
const directRoutes = document.querySelector('#direct-routes');
const transferRoutes = document.querySelector('#transfer-routes');
const apiWarning = document.querySelector('#api-warning');

let currentLatitude = null;
let currentLongitude = null;

function setLocationButton(loading) {
  locationButton.disabled = loading;
  locationButton.textContent = loading ? '위치 확인 중...' : '📍 현재 위치 확인';
}

async function getCurrentLocation() {
  if (!navigator.geolocation) {
    locationStatus.textContent = '이 브라우저는 위치 기능을 지원하지 않습니다.';
    return;
  }

  setLocationButton(true);
  locationStatus.textContent = '현재 위치를 확인하고 주변 정류장을 검색하고 있습니다.';
  nearbyStops.hidden = true;
  nearbyStops.replaceChildren();

  navigator.geolocation.getCurrentPosition(async (position) => {
    currentLatitude = position.coords.latitude;
    currentLongitude = position.coords.longitude;
    originInput.value = '현재 위치';

    try {
      const query = new URLSearchParams({
        lat: String(currentLatitude),
        lon: String(currentLongitude)
      });
      const response = await fetch('/api/stops?' + query.toString());
      const data = await response.json();
      if (!response.ok || data.status !== 'success') {
        throw new Error(data.message || '주변 정류장 조회에 실패했습니다.');
      }

      const stops = Array.isArray(data.stops) ? data.stops : [];
      locationStatus.textContent = stops.length
        ? '현재 위치 확인 완료! 주변 정류장 ' + stops.length + '곳을 찾았습니다.'
        : '위치는 확인했지만 주변 정류장을 찾지 못했습니다.';
      if (stops.length) {
        nearbyStops.hidden = false;
        const title = document.createElement('strong');
        title.textContent = '가까운 정류장';
        nearbyStops.append(title);
        stops.slice(0, 5).forEach((stop) => {
          const item = document.createElement('span');
          const distance = stop.distance ? ' · ' + stop.distance + 'm' : '';
          item.textContent = (stop.name || '정류장') + distance;
          nearbyStops.append(item);
        });
      }
    } catch (error) {
      console.error('주변 정류장 API 오류:', error);
      locationStatus.textContent = '현재 위치 확인 완료! (GPS 정상) 주변 정류장 조회만 실패했습니다: ' + error.message;
    } finally {
      setLocationButton(false);
    }
  }, (error) => {
    const messages = {
      1: '위치 권한이 거부되었습니다. 브라우저에서 위치 권한을 허용해 주세요.',
      2: '현재 위치를 확인할 수 없습니다.',
      3: '위치 확인 시간이 초과되었습니다. 다시 시도해 주세요.'
    };
    locationStatus.textContent = messages[error.code] || '위치를 확인하지 못했습니다.';
    setLocationButton(false);
  }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 });
}

function collectObjects(value, output = []) {
  if (Array.isArray(value)) {
    value.forEach((item) => collectObjects(item, output));
  } else if (value && typeof value === 'object') {
    output.push(value);
    Object.values(value).forEach((item) => collectObjects(item, output));
  }
  return output;
}

function firstValue(objects, names) {
  for (const object of objects) {
    for (const name of names) {
      const value = object[name];
      if (value !== undefined && value !== null && String(value).trim() !== '') {
        return String(value);
      }
    }
  }
  return '';
}

function formatDuration(value) {
  if (!value) return '';
  const number = Number(String(value).replace(/[^0-9.]/g, ''));
  if (!Number.isFinite(number) || number <= 0) return String(value);
  if (number >= 60 && number % 60 === 0) return (number / 60) + '시간';
  return Math.round(number) + '분';
}

function createMapUrl(origin, destination) {
  const url = new URL('https://www.google.com/maps/dir/');
  url.searchParams.set('api', '1');
  url.searchParams.set('origin', origin);
  url.searchParams.set('destination', destination);
  url.searchParams.set('travelmode', 'transit');
  return url.toString();
}

function createRouteCard(route, index, groupName, fallbackOrigin, fallbackDestination) {
  const card = document.createElement('article');
  card.className = 'route-card';
  card.tabIndex = 0;
  card.setAttribute('role', 'link');

  const objects = collectObjects(route);
  const name = firstValue(objects, ['routeNm', 'busRouteNm', 'routeName', 'lineName', 'subwayNm']);
  const board = firstValue(objects, ['fname', 'startStationNm', 'boardingStation', 'fromName']);
  const alight = firstValue([...objects].reverse(), ['tname', 'endStationNm', 'alightingStation', 'toName']);
  const time = firstValue(objects, ['totalTime', 'totTime', 'time', 'travelTime', 'duration']);
  const distance = firstValue(objects, ['distance', 'totalDistance']);
  const arrivalStopId = firstValue(objects, ['stId', 'stationId', 'station_id']);
  const arrivalRouteId = firstValue(objects, ['busRouteId', 'routeId']);
  const arrivalOrder = firstValue(objects, ['ord', 'stationOrd', 'seq', 'startOrd']);
  const description = firstValue(objects, ['description', 'dataString']);

  // 승차·하차 정류장 정보가 있으면 해당 정류장을, 없으면 검색한 출발지·목적지를 지도에 전달합니다.
  const mapOrigin = board || fallbackOrigin;
  const mapDestination = alight || fallbackDestination;
  const mapUrl = createMapUrl(mapOrigin, mapDestination);
  card.setAttribute('aria-label', (name || groupName + ' ' + (index + 1)) + ' 경로를 지도에서 확인');

  const openMap = () => window.open(mapUrl, '_blank', 'noopener,noreferrer');
  card.addEventListener('click', openMap);
  card.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      openMap();
    }
  });

  const heading = document.createElement('h4');
  heading.textContent = name || (groupName + ' ' + (index + 1));
  card.append(heading);

  if (board || alight) {
    const stops = document.createElement('p');
    stops.className = 'route-stops';
    stops.textContent = (board || '승차 위치 정보 없음') + ' → ' + (alight || '하차 위치 정보 없음');
    card.append(stops);
  }

  const meta = document.createElement('p');
  meta.className = 'route-meta';
  const parts = [];
  if (time) parts.push('목적지까지 약 ' + formatDuration(time));
  if (distance) parts.push('거리 ' + distance);
  meta.textContent = parts.length ? parts.join(' · ') : '목적지까지 소요시간 정보 없음';
  card.append(meta);

  const arrival = document.createElement('p');
  arrival.className = 'route-arrival';
  arrival.textContent = '탑승 정류장 버스 도착 예상: 조회 중...';
  card.append(arrival);

  if (arrivalStopId && arrivalRouteId && arrivalOrder) {
    const arrivalQuery = new URLSearchParams({
      stId: arrivalStopId,
      busRouteId: arrivalRouteId,
      ord: arrivalOrder
    });
    fetch('/api/arrival?' + arrivalQuery.toString())
      .then((response) => response.json())
      .then((data) => {
        if (data.status === 'success' && data.first) {
          arrival.textContent = '탑승 정류장 버스 도착 예상: ' + data.first;
          if (data.second) arrival.textContent += ' · 다음 버스: ' + data.second;
        } else {
          arrival.textContent = '탑승 정류장 버스 도착 예상: 확인할 수 없습니다.';
          arrival.title = data.message || '도착정보가 제공되지 않았습니다.';
        }
      })
      .catch(() => {
        arrival.textContent = '탑승 정류장 버스 도착 예상: 조회 실패';
      });
  } else if (name && board) {
    const arrivalQuery = new URLSearchParams({
      routeName: name,
      stationName: board
    });
    fetch('/api/arrival?' + arrivalQuery.toString())
      .then((response) => response.json())
      .then((data) => {
        if (data.status === 'success' && data.first) {
          arrival.textContent = '탑승 정류장 버스 도착 예상: ' + data.first;
          if (data.second) arrival.textContent += ' · 다음 버스: ' + data.second;
        } else {
          arrival.textContent = '탑승 정류장 버스 도착 예상: 확인할 수 없습니다.';
          arrival.title = data.message || '노선 또는 정류장 정보를 확인하지 못했습니다.';
        }
      })
      .catch(() => {
        arrival.textContent = '탑승 정류장 버스 도착 예상: 조회 실패';
      });
  } else {
    arrival.textContent = '탑승 정류장 버스 도착 예상: 경로의 노선·정류장 이름 부족';
    arrival.title = '실시간 도착정보 조회를 위해 버스 번호와 탑승 정류장 이름이 필요합니다.';
  }

  const mapHint = document.createElement('p');
  mapHint.className = 'route-map-hint';
  mapHint.textContent = '눌러서 지도에서 경로 확인 ↗';
  card.append(mapHint);

  if (description && !name) {
    const detail = document.createElement('p');
    detail.className = 'route-detail';
    detail.textContent = description.slice(0, 500);
    card.append(detail);
  }

  return card;
}

function renderGroup(container, routes, label, origin, destination) {
  container.replaceChildren();
  if (!Array.isArray(routes) || routes.length === 0) {
    const empty = document.createElement('p');
    empty.className = 'no-route';
    empty.textContent = '조회된 ' + label + '가 없습니다.';
    container.append(empty);
    return;
  }
  routes.slice(0, 6).forEach((route, index) => {
    container.append(createRouteCard(route, index, label, origin, destination));
  });
}

async function searchRoutes(event) {
  event.preventDefault();
  errorMessage.textContent = '';
  apiWarning.hidden = true;
  const origin = originInput.value.trim();
  const destination = destinationInput.value.trim();

  if (!origin || !destination) {
    errorMessage.textContent = '출발지와 도착지를 모두 입력해 주세요.';
    return;
  }
  if (origin !== '현재 위치' && origin === destination) {
    errorMessage.textContent = '출발지와 도착지가 같습니다.';
    return;
  }

  const button = form.querySelector('.primary');
  button.disabled = true;
  button.textContent = '경로 검색 중...';
  routeResults.hidden = false;
  emptyState.hidden = true;
  resultSummary.textContent = '서울시 교통정보 서버에서 경로를 찾고 있습니다.';
  directRoutes.replaceChildren();
  transferRoutes.replaceChildren();

  try {
    const query = new URLSearchParams({ destination });
    if (currentLatitude !== null && currentLongitude !== null && origin === '현재 위치') {
      query.set('lat', String(currentLatitude));
      query.set('lon', String(currentLongitude));
    } else {
      query.set('origin', origin);
    }

    const response = await fetch('/api/routes?' + query.toString());
    const data = await response.json();
    if (!response.ok || data.status !== 'success') {
      throw new Error(data.message || '경로 검색에 실패했습니다.');
    }

    const startName = data.origin?.name || origin;
    const endName = data.destination?.name || destination;

    if (data.same_location) {
      resultSummary.textContent = '현재 위치가 ' + endName + ' 근처입니다. 이미 목적지에 도착해 있어 대중교통 경로가 필요하지 않습니다.';
      directRoutes.replaceChildren();
      transferRoutes.replaceChildren();
      apiWarning.hidden = true;
      return;
    }

    resultSummary.textContent = startName + ' → ' + endName + ' 경로 검색 결과입니다. 원하는 경로 카드를 누르면 지도에서 자세히 볼 수 있습니다.';
    renderGroup(directRoutes, data.direct_routes, '직행 버스', startName, endName);
    renderGroup(transferRoutes, data.transfer_routes, '환승 경로', startName, endName);

    if (Array.isArray(data.warnings) && data.warnings.length) {
      apiWarning.hidden = false;
      apiWarning.textContent = data.warnings.join(' / ');
    }

    if ((!data.direct_routes || data.direct_routes.length === 0) &&
        (!data.transfer_routes || data.transfer_routes.length === 0)) {
      apiWarning.hidden = false;
      apiWarning.textContent = '검색된 경로가 없습니다. 목적지 이름을 바꾸거나 출발 위치를 다시 확인해 주세요.';
    }
  } catch (error) {
    console.error('경로 검색 오류:', error);
    resultSummary.textContent = '서울시 경로 API에서 경로를 가져오지 못했습니다.';
    apiWarning.hidden = false;
    apiWarning.replaceChildren();
    apiWarning.append(document.createTextNode('실패 원인: ' + (error.message || '알 수 없는 오류') + ' 실제 대중교통 경로는 아래 지도에서 계속 확인할 수 있습니다. '));

    const fallbackUrl = new URL('https://www.google.com/maps/dir/');
    fallbackUrl.searchParams.set('api', '1');
    if (origin === '현재 위치' && currentLatitude !== null && currentLongitude !== null) {
      fallbackUrl.searchParams.set('origin', currentLatitude + ',' + currentLongitude);
    } else {
      fallbackUrl.searchParams.set('origin', origin);
    }
    fallbackUrl.searchParams.set('destination', destination);
    fallbackUrl.searchParams.set('travelmode', 'transit');

    const fallbackLink = document.createElement('a');
    fallbackLink.href = fallbackUrl.toString();
    fallbackLink.target = '_blank';
    fallbackLink.rel = 'noopener noreferrer';
    fallbackLink.textContent = 'Google 지도에서 대중교통 경로 확인하기';
    fallbackLink.style.display = 'inline-block';
    fallbackLink.style.marginTop = '10px';
    fallbackLink.style.fontWeight = '700';
    apiWarning.append(document.createElement('br'), fallbackLink);
  } finally {
    button.disabled = false;
    button.textContent = '경로 검색';
  }
}

locationButton.addEventListener('click', getCurrentLocation);
originInput.addEventListener('input', () => {
  if (originInput.value.trim() !== '현재 위치') {
    currentLatitude = null;
    currentLongitude = null;
    nearbyStops.hidden = true;
  }
});
form.addEventListener('submit', searchRoutes);
