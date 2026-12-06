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
