'use strict';

const form = document.querySelector('#route-form');
const originInput = document.querySelector('#origin');
const destinationInput = document.querySelector('#destination');
const locationButton = document.querySelector('#location-button');
const locationStatus = document.querySelector('#location-status');
const errorMessage = document.querySelector('#form-error');
const emptyState = document.querySelector('#empty-state');
const searchSummary = document.querySelector('#search-summary');
const summaryText = document.querySelector('#summary-text');

let currentLatitude = null;
let currentLongitude = null;

async function getCurrentLocation() {
  if (!navigator.geolocation) {
    locationStatus.textContent = '이 브라우저는 위치 기능을 지원하지 않습니다.';
    return;
  }

  locationButton.disabled = true;
  locationButton.textContent = '위치 확인 중...';
  locationStatus.textContent = '현재 위치를 확인하고 주변 정류소를 검색하고 있습니다.';

  navigator.geolocation.getCurrentPosition(async (position) => {
    currentLatitude = position.coords.latitude;
    currentLongitude = position.coords.longitude;
    originInput.value = '현재 위치';

    try {
      const response = await fetch(
        `/api/stops?lat=${encodeURIComponent(currentLatitude)}&lon=${encodeURIComponent(currentLongitude)}`
      );
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.message || `서버 오류 (${response.status})`);
      }

      if (data.status === 'success') {
        const stops = Array.isArray(data.stops) ? data.stops : [];
        locationStatus.textContent = stops.length
          ? `현재 위치 확인 완료! 주변 정류소 ${stops.length}곳을 찾았습니다.`
          : '현재 위치는 확인했지만 주변 정류소가 검색되지 않았습니다.';
        console.log('주변 정류소:', stops);
      } else {
        locationStatus.textContent = data.message || '정류소 조회에 실패했습니다.';
      }
    } catch (error) {
      console.error('정류소 API 오류:', error);
      locationStatus.textContent = `위치는 확인했지만 정류소 조회에 실패했습니다: ${error.message}`;
    } finally {
      locationButton.disabled = false;
      locationButton.textContent = '📍 현재 위치 확인';
    }
  }, (error) => {
    console.error(error);
    const messages = {
      1: '위치 권한이 거부되었습니다. 브라우저에서 위치 권한을 허용해 주세요.',
      2: '현재 위치를 확인할 수 없습니다.',
      3: '위치 확인 시간이 초과되었습니다. 다시 시도해 주세요.'
    };
    locationStatus.textContent = messages[error.code] || '위치를 확인하지 못했습니다.';
    locationButton.disabled = false;
    locationButton.textContent = '📍 현재 위치 확인';
  }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
}

locationButton.addEventListener('click', getCurrentLocation);

form.addEventListener('submit', (event) => {
  event.preventDefault();
  const origin = originInput.value.trim();
  const destination = destinationInput.value.trim();
  errorMessage.textContent = '';

  if (!origin || !destination) {
    errorMessage.textContent = '출발지와 도착지를 모두 입력해 주세요.';
    return;
  }
  if (origin === destination) {
    errorMessage.textContent = '출발지와 도착지가 같습니다.';
    return;
  }

  emptyState.hidden = true;
  searchSummary.hidden = false;
  summaryText.textContent = `${origin}에서 ${destination}까지의 경로 검색 화면입니다. 주변 정류소 조회는 연결되었으며, 목적지 경로 검색은 다음 단계에서 연결합니다.`;
});
