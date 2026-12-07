#!/bin/sh
# 펌웨어 호스트 테스트: 로직 단위테스트 + 전체 스케치 시뮬레이션 빌드
set -e
cd "$(dirname "$0")"
mkdir -p build
CXXFLAGS="-std=c++11 -Wall -Wextra -Werror -Wno-unused-parameter"
g++ $CXXFLAGS -o build/test_logic test_logic.cpp
./build/test_logic
g++ $CXXFLAGS -Imock -o build/fw_sim sim_main.cpp
./build/fw_sim < scenario_fire.txt > build/scenario_out.jsonl
echo "fw_sim OK ($(wc -l < build/scenario_out.jsonl) lines)"
# 다른 센서 조합도 빌드·실행 (INA226 / PC817 / LDR)
for f in "-DCURRENT_SENSOR=2" "-DCURRENT_SENSOR=3" "-DLAMP_SENSOR_BH1750=0"; do
  g++ $CXXFLAGS -Imock $f -o build/fw_sim_alt sim_main.cpp
  ./build/fw_sim_alt < scenario_fire.txt > build/alt_out.jsonl
  grep -q '"ev":"BOOT"' build/alt_out.jsonl
  echo "fw_sim $f OK"
done
