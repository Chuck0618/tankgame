CXX ?= g++
PYTHON ?= python3
CPPFLAGS := -Ithird_party -Ithird_party/asio -Ithird_party/websocketpp -Iarena
CXXFLAGS := -std=c++17 -O2 -Wall -Wextra -Wpedantic -pthread -DASIO_STANDALONE
BUILD_DIR ?= build
SERVER_SOURCES := arena/main.cpp arena/engine.cpp arena/server.cpp arena/presets.cpp arena/stats.cpp
ENGINE_TEST := $(BUILD_DIR)/engine-test
SERVER := $(BUILD_DIR)/tank-server

.PHONY: all unit test integration run clean
all: $(SERVER)

$(SERVER): $(SERVER_SOURCES) arena/arena.hpp arena/server.hpp arena/stats.hpp arena/presets.hpp $(wildcard presets/*.py)
	mkdir -p $(BUILD_DIR)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) $(SERVER_SOURCES) -o $@.tmp -lz
	mv $@.tmp $@

$(ENGINE_TEST): tests/engine_test.cpp arena/engine.cpp arena/arena.hpp
	mkdir -p $(BUILD_DIR)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) tests/engine_test.cpp arena/engine.cpp -o $@.tmp
	mv $@.tmp $@

unit: $(ENGINE_TEST)
	$(ENGINE_TEST)

integration: $(SERVER)
	PYTHONPATH=$${PYTHONPATH:-} $(PYTHON) tests/integration.py

test: unit integration

run: $(SERVER)
	PYTHON=$(PYTHON) bash run.sh

clean:
	rm -rf $(BUILD_DIR)
