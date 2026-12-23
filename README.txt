안심버스 프로젝트

파일:
- index.html: 웹 화면
- style.css: 화면 디자인
- app.js: GPS 및 화면 동작
- server.py: 웹 서버 및 API 임시 응답
- render.yaml: Render 배포 설정

현재 상태:
- GPS 위치 권한 및 좌표 확인 기능
- 서버 연결 확인 기능
- 실제 서울시 버스 정류장/노선/도착 정보는 API 인증키 연결 전이므로 제공되지 않습니다.

Render 배포:
1. GitHub 저장소에 이 폴더 안의 파일을 업로드합니다.
2. Render에서 New + > Web Service를 선택합니다.
3. GitHub 저장소 ansim-bus를 연결합니다.
4. Runtime Python, Start Command python server.py를 확인하고 Deploy합니다.

주의:
API 인증키는 HTML이나 JavaScript에 직접 넣지 말고 서버 환경변수로 보관해야 합니다.
