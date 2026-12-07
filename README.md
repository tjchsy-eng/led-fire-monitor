# P형 수신기 LED 화재구역 인식 (1단계)

## 설치
```
pip install -r requirements.txt
```
(마우스 ROI 설정 GUI 사용 시 `opencv-python` 필요, headless 버전 X)

## 카메라 없이 바로 확인
```
python -m fire_led demo --out demo_out
python -m pytest -q
```
→ `demo_out/annotated.avi`, `demo_out/snapshots/`, `demo_out/events.jsonl`

## 실제 수신기 설정 (프로필 = 브랜드/모델별)
1. 평상시 사진: `python -m fire_led capture --source 0 --out normal.png`
2. 램프시험 버튼 누른 상태 사진: `python -m fire_led capture --source 0 --out lamp.png`
3. LED 자동 검출: `python -m fire_led autosetup --profile-dir profiles/브랜드_모델 --brand 브랜드 --model 모델 --normal normal.png --lamp lamp.png`
   - 또는 마우스 지정: `python -m fire_led setup --profile-dir profiles/브랜드_모델 --image normal.png`
4. `profiles/브랜드_모델/profile.json` 에서 구역명(name)/위치(location) 수정, `zones_preview.png` 로 확인

## 폰 실시간 카메라 (PC + 같은 Wi-Fi)
Windows: `start_web.bat` 더블클릭 / 또는 `python -m fire_led web`
1. 출력된 `https://PC-IP:8443/` 를 폰에서 열기
2. "안전하지 않음" 경고 → [고급] → [계속 진행] (자체 서명 인증서, 최초 1회)
3. [실시간 카메라] → 카메라 허용 → ①기준 저장(소등) → ②자동검출(램프시험) → ③감시 시작
- 접속 안 되면 Windows 방화벽에서 Python 허용(개인 네트워크)
- `--http` 옵션: 실시간 카메라 대신 동영상 촬영만

## 감시 실행
```
python -m fire_led run --profile profiles/브랜드_모델 --source 0 --display
```
- `--source` : 카메라 번호 / 영상파일 / RTSP 주소
- `--trigger` : `always`(기본) | `file:경로`(파일 존재 시 카메라 ON) | `current`(2단계 주경종 전류)
- `--hold 60` : 트리거 해제 후 카메라 유지 시간(초)
- `--webhook URL` : 이벤트 JSON POST

## 기준 사진 비교 + 센서 연동 (v0.4)
- ① 기준 사진 촬영: 화재 표시 없는 평상시 사진을 저장 → 이 사진보다 밝아진 LED색 픽셀만 점등으로 판정 (붉은 스티커·상시 점등 표시등·조명 변화 오탐 감소)
- 센서 연동: 대표화재램프 조도센서 AND 주경종 전류센서가 모두 동작하면 카메라 ON + 경계구역 인식 시작, 해제 후 유지시간 지나면 카메라 OFF
- 웹: [조도센서]/[전류센서] 실험 버튼 / Python: `--trigger sensors:<폴더>` (폴더/lux, 폴더/current 파일로 시뮬레이션), 실제 하드웨어는 `DualSensorTrigger` 의 센서 `read()` 구현

## 수신기 표시 방식 (v0.5): LED 점등 / 문자 모니터 / 혼용
- 웹 화면 [수신기 표시 방식]에서 프로필별로 선택
- 문자 모니터: [② 문자 영역 지정]으로 수신기 화면을 드래그 → 문자 인식(OCR, tesseract.js 한국어) → 화재/설비동작 키워드면 경보, 고장 키워드는 기록
- 기준 사진 촬영 때 모니터에 떠 있던 문장(예: "P형 화재수신기 정상")은 무시, 2회 연속 인식 시 확정
- 키워드는 [인식 키워드]에서 수정 / Python: `fire_led/text_detector.py` (pytesseract 선택 설치)

## 오탐 방지 파라미터 (profile.json → thresholds)
| 항목 | 의미 |
|---|---|
| s_min / v_min | 채도·밝기 최소값 (백색 반사광 배제) |
| min_ratio | ROI 내 점등 픽셀 비율 |
| min_ratio_delta | 평상시 대비 증가량 (주변광 배제) |
| use_reference_diff / min_v_delta | 기준 사진 대비 밝기 증가 판정 |
| window / on_count | 최근 window 프레임 중 on_count 이상 점등 시 화재 확정 (순간 노이즈 배제) |
| off_hold_frames | 이 프레임 동안 계속 소등이어야 복구 (점멸 LED 대응) |
| blink_transitions | 점멸/점등 구분 기준 |

패널 위치 틀어짐: 기준 이미지와 ORB 특징점 매칭 → 호모그래피로 자동 보정 (`align`).

## 이벤트
`FIRE_ON`(화재 발생) / `FIRE_MODE`(점등↔점멸 변경) / `FIRE_OFF`(복구)

## 아두이노 센서 트리거 (v0.6.1)
조도(BH1750) + 주경종 선로 분할형 DC 클램프 전류센서 → 카메라 자동 기동 (수신기 비개조). 부품·배선도·펌웨어·교정: [arduino/README.md](arduino/README.md)
```
python -m fire_led run --profile profiles/브랜드_모델 --source 0 --trigger serial:COM3
python -m fire_led arduino --port COM3 --stat
```

## 2단계 연동 지점
`fire_led/trigger.py` → `CurrentSensorTrigger.read_current()` 만 구현하면 주경종 전류로 카메라 자동 ON/OFF.
