# 아두이노 센서 트리거 (조도 + 전류 → 카메라 자동 기동)

**수신기 비개조**: 대표화재램프 앞 조도센서(BH1750) + 주경종 선로에 끼우는 **분할형 DC 클램프 전류센서** (누전경보기 ZCT처럼 체결, 선로 절단·접속 없음).
둘 다 감지 → 카메라 USB 전원 릴레이 ON + PC로 `CAM_ON` 전송 → `fire_led`가 경계구역 LED를 인식해 화재구역 표시.

> 주경종은 **DC 24V**라 누전경보기용 ZCT/CT(교류 전용)로는 감지 불가 → 직류용 분할형 센서 필요.
> 저가 홀(Hall) 분할형은 정격이 수십 A급이라 주경종 전류(수십~수백 mA)는 분해능 부족 → **mA급은 플럭스게이트 방식** 사용.
> 클램프는 **BELL(+) 한 가닥만** 통과 (두 가닥을 같이 물리면 왕복 전류가 상쇄되어 0 — 누전 검출 원리와 반대).

![배선도](docs/wiring.png)  (원본 벡터: `docs/wiring.svg`)

## 1. 구성품 (BOM) — 가격·링크 2026-12-06 확인

| # | 부품 | 모델 | 수량 | 가격(VAT포함) | 구매 링크 |
|---|---|---|---|---|---|
| 1 | 아두이노 | UNO R3 호환 (CH340) | 1 | 5,300원 | [메카솔루션](https://www.mechasolution.com/goods/goods_view.php?goodsNo=8851) · 정품 대안 UNO R4 Minima ABX00080 [RS](https://kr.rs-online.com/web/p/arduino/2870668) |
| 2 | 조도센서 | BH1750 모듈 GY-302 | 1 | 3,080원 | [아이씨뱅큐](https://www.icbanq.com/P016195863) · [디바이스마트](https://www.devicemart.co.kr/goods/view?no=1289977) |
| 3 | 전류센서 (클램프) | 분할형 DC 플럭스게이트 전류센서, **0~100mA(또는 0~200mA) → 0~5V**, Ø19mm, ±12V (예: CHENYANG CYCT04-xnST) | 1 | 견적 문의 (해외 산업용) | [제조사 사양](https://www.chenyang-gmbh.com/en/split-core-dc-leakage-current-sensor-cyct04-xnst.html) · 검색어 `split core DC leakage current sensor 100mA`, `직류 누설전류 센서 분할형` |
| 3a | 센서 전원 | 12V 어댑터(KC) + 12V→±12V 절연 DC-DC 2W | 1 | 약 1~2만원 | 검색어 `DC-DC 12V to ±12V 절연 2W`, `12V 1A 어댑터 KC` |
| 3b | 입력 보호 | 10kΩ 저항 + 5.1V 제너다이오드 (1N4733A) | 1 | 수백원 | 검색어 `1N4733A` |
| 3c | (실험실 기준값용, 선택) | INA226 모듈 CJMCU-226 (직렬 션트) | 1 | 약 3천원 | 검색어 `CJMCU-226 INA226` · [쿠팡](https://www.coupang.com/vp/products/9596710713) — 실험실 모의 회로에서 클램프 정확도 비교용, **현장 설치 X** |
| 4 | 릴레이 | 1채널 5V 릴레이 모듈 | 1 | 6,380원 | [아이씨뱅큐](https://www.icbanq.com/P016528447) · [디바이스마트 SZH-EK093](https://www.devicemart.co.kr/goods/view?no=1320897) |
| 5 | 카메라 | USB UVC 1080p (예: 로지텍 C920 PRO) | 1 | 76,000~79,000원 | [컴퓨존](https://www.compuzone.co.kr/product/product_detail.htm?ProductNo=520160) |
| 6 | (대안B) 포토커플러 | PC817 4채널 절연 모듈 | 1 | 10,120원 | [아이씨뱅큐](https://www.icbanq.com/P015163213) · [디바이스마트](https://www.devicemart.co.kr/goods/view?no=12501928) |
| 7 | 시험 버튼 | 택트 스위치 12mm | 1 | 수백원 | 검색어 `택트스위치 12mm` |
| 8 | USB 연장선 | USB-A 수/암 1m (VBUS 절단용) | 1 | 2~3천원 | 검색어 `USB 2.0 연장 케이블 1m` |
| 9 | 차광 튜브 | 흑색 수축튜브 φ20 (또는 3D 프린트 후드) | 1 | 1~2천원 | 검색어 `흑색 수축튜브 20mm` |
| 10 | 잡자재 | 점퍼선, 만능기판, 5.08mm 2P 터미널블록, ABS 케이스 | 1식 | 약 1만원 | 검색어 `ABS 케이스 100x68x50` |
| 11 | PC | 기존 PC/미니PC (Python 3.9+) | 1 | 보유품 | – |

**합계: 클램프 센서 견적 + 약 12만원**(카메라·전원 포함, PC 제외). 클램프 센서 구매 전 주경종 실제 전류를 DC mA 측정 가능한 클램프미터로 확인해 범위(100/200mA) 선택.

센서 데이터시트: 클램프 CYCT04 (CHENYANG, 0~100mA~1A, 출력 0~5V/4~20mA, ±1%, 응답 ≤120ms) · BH1750FVI (ROHM) [DigiKey](https://www.digikey.com/en/products/detail/rohm-semiconductor/BH1750FVI-TR/2041441) · INA226 (TI, SBOS547B) [ti.com](https://www.ti.com/product/INA226), [PDF](https://www.ti.com/lit/gpn/INA226)

### 센서 선정 근거
| 후보 | 판정 | 근거 |
|---|---|---|
| **BH1750** | ✅ 채택 | 디지털 lx 출력(교정 불필요), 1~65535 lx, 사람 눈 감도(560nm 피크), I2C |
| LDR(CdS) | 대안(시제품만) | 비선형·온도 드리프트·응답 느림, **카드뮴 함유 → RoHS 제한으로 제품화 부적합** |
| **분할형 DC 플럭스게이트 클램프** | ✅ 채택 | 선로 무절단·완전 절연, DC mA급(0~100mA), 0~5V → 아두이노 10bit에서 약 0.1mA 분해능 |
| 누전경보기 ZCT / CT(SCT-013) | ✗ | 교류 전용 (DC에서는 출력 없음) |
| 분할형 홀 센서(저가) | ✗ | 정격 수십 A급 → 50mA는 출력 수 mV, 오프셋 드리프트에 묻힘 |
| INA226 직렬 션트 | 실험실용 | 정밀(0.025mA)하나 선로에 직렬 삽입 필요 → 현장 설치 X, 클램프 정확도 검증 기준기로 사용 |
| ACS712 / INA219 | ✗ | 직렬 삽입 + (ACS712 분해능 부족 / INA219 26V 한계) |
| PC817 전압 감지 | ✗(현장) | 단자 접속 필요 |

## 2. 핀맵

| 아두이노 | 연결 | 비고 |
|---|---|---|
| 5V | BH1750 VCC, 릴레이 VCC | |
| GND | 각 모듈 GND, 시험버튼, 클램프 센서 0V | 주경종 회로와 전기적 연결 없음 |
| A1 | 클램프 센서 OUT → 10kΩ → A1, A1–GND 5.1V 제너 | 0~5V, 과전압 보호 |
| A4 / SDA | BH1750 SDA (INA226 사용 시 공용) | 모듈 풀업 내장 |
| A5 / SCL | BH1750 SCL (INA226 사용 시 공용) | |
| D7 | 릴레이 IN | LOW=ON (`RELAY_ACTIVE_LOW`) |
| D3 | 시험 버튼 → GND | 내부 풀업 |
| D13 | 내장 LED | 대기 2초 깜빡 / 트리거 점등 / 구역 인식 빠른 점멸 |
| A0 | (대안A) LDR+10kΩ 분압 | `LAMP_SENSOR_BH1750 0` |
| D2 | (대안) PC817 출력 | `CURRENT_SENSOR 3` |

| 센서 | 연결 |
|---|---|
| BH1750 ADDR | GND → 주소 0x23 |
| 클램프 센서 | 주경종 BELL(+) 선 **한 가닥**에 체결, 화살표 = 수신기→주경종 방향 |
| 클램프 ±12V / 0V | ±12V 절연 DC-DC 출력 / 0V는 아두이노 GND와 공통 |
| 릴레이 COM/NO | USB 연장선의 **적색(VBUS)선만** 절단해 연결. 흰/녹/흑선은 직결 |

## 3. 설치·업로드
1. Arduino IDE 2.x → `arduino/fire_cam_trigger/fire_cam_trigger.ino` 열기 (외부 라이브러리 불필요) → 보드 `Arduino Uno` (또는 Nano / UNO R4 Minima) → 업로드
   - 센서 선택: 스케치 상단 `CURRENT_SENSOR` = 1 클램프(기본) / 2 INA226(실험실) / 3 PC817
2. PC: `pip install -r requirements.txt`
3. 확인: `python -m fire_led arduino --port COM3 --stat` → BOOT/CFG 출력, 1초마다 lux·mA 표시
4. 감시: `python -m fire_led run --profile profiles/브랜드_모델 --source 0 --trigger serial:COM3`
   - 카메라는 아두이노 `CAM_ON`일 때만 열림, 인식된 화재구역은 `ZONE Zxx ON`으로 아두이노에 회신
   - `--failsafe` : 아두이노 수신 끊기면 카메라 계속 ON

## 4. 현장 교정 (설치 후 1회)
```
python -m fire_led arduino --port COM3 --stat
```
1. 평상시 lux 확인 (예: 5 lx)
2. 수신기 **램프시험** → 대표화재램프 lux 확인 (예: 300 lx) → `LUX_ABS` = 그 값의 1/3 정도
3. **주경종 시험** → mA 확인 (예: 80 mA) → `MA_ON` = 50%, `MA_OFF` = 25%
4. 주경종 정지 상태에서 `CAL` → 클램프 영점 맞춤 (이후 자동 영점추적)
5. 센서 사양이 다르면: `SET CLAMP_FS 200`(풀스케일 mA), 4~20mA 출력형+250Ω이면 `SET CLAMP_V0 1` (1V 미만 = 단선 고장 검출)
```
python -m fire_led arduino --port COM3 --cmd "SET LUX_ABS 100" --cmd "SET MA_ON 40" --cmd "SET MA_OFF 20" --cmd SAVE --seconds 3
```

| 명령 | 기능 |
|---|---|
| `PING` / `GET` | 응답 / 설정 출력 |
| `SET LUX_ABS 30` | 램프 절대 임계(lx) |
| `SET LUX_RATIO 3` | 평상시 대비 배수 임계 (주변광 적응) |
| `SET MA_ON 20` / `SET MA_OFF 10` | 전류 ON/OFF 임계(mA, 히스테리시스) |
| `SET ON_COUNT 3` | 연속 N회(150ms 간격) 초과 시 확정 |
| `SET LAMP_HOLD 3000` | 점멸 램프 대응 소등 유지(ms) |
| `SET CAM_HOLD 60000` | 트리거 해제 후 카메라 유지(ms) |
| `SET MODE 1` | 1=조도AND전류, 0=OR |
| `SET LATCH 1` | 트리거 후 램프 켜져 있으면 주경종 정지해도 유지 |
| `CAM ON/OFF/AUTO` | 카메라 강제 제어 |
| `SET CLAMP_FS 100` | 클램프 풀스케일(mA) |
| `SET CLAMP_V0 0` / `SET CLAMP_V1 5` | 0mA / 풀스케일 출력 전압 |
| `SET VREF 5.0` | ADC 기준전압 (USB 5V 실측값 입력 시 정확도↑) |
| `SET AUTOZERO 1` | 전류 OFF 중 영점 자동추적 (±5% FS 제한) |
| `CAL` / `SAVE` / `RESET` | 조도 재학습 + 클램프 영점 / EEPROM 저장 / 기본값 |

## 5. 판정 로직 (`trigger_logic.h`)
- 램프 ON: `lux ≥ max(LUX_ABS, baseline×LUX_RATIO)` 가 ON_COUNT회 연속. baseline은 램프 꺼져 있을 때만 EMA 학습
- 램프 OFF: LAMP_HOLD 동안 계속 임계 미만 (점멸 램프 유지)
- 전류: 클램프 16회 평균, |mA| 사용, MA_ON/MA_OFF 히스테리시스 + CUR_HOLD, 영점 자동추적(온도 드리프트)
- 트리거: 램프 AND 전류 (LATCH: 이후 램프만으로 유지). 시험버튼은 강제 트리거
- 센서 고장(I2C 무응답, 4~20mA 단선): 해당 센서 제외하고 남은 센서로 판정 + `FAULT` 이벤트 (fail-safe)
- 카메라: 트리거 ON 즉시, 해제 후 CAM_HOLD 유지. 워치독 2초(AVR), I2C 타임아웃, millis() 오버플로 안전

## 6. 시리얼 이벤트 (115200, JSON Lines)
```
{"ev":"TRIG_ON","t":7350,"lux":250.0,"base":5.8,"th":30.0,"ma":85.0,"v":24.00,"lamp":1,"cur":1,"trig":1,"cam":1,"flt":0}
```
`BOOT, CFG, STAT(1초), LAMP_ON/OFF, CUR_ON/OFF, TRIG_ON/OFF, CAM_ON/OFF, FAULT, PONG, OK, ERR` → PC는 `arduino_events.jsonl`에 `pc_time`과 함께 기록 (지연시간 분석용)

## 7. 검증
```
sh arduino/test_host/run_tests.sh      # 판정 로직 단위테스트 + .ino 전체를 PC에서 빌드·시나리오 실행
python -m pytest -q                    # PC 연동 포함 전체 테스트
```
GitHub Actions(`.github/workflows/arduino.yml`)가 UNO R3 / Nano / UNO R4 Minima 실제 툴체인으로 컴파일.
