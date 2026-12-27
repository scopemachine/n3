# n3 C runtime: build the tests twice (optimised, and with the address and undefined-behaviour sanitisers), those
# with a second thread a third time (with the thread sanitiser), and run them against the golden vectors.
#
#   make -C runtime test    (inside the n3-env container; BUILD must be writable)
#   make -C runtime lib     the runtime, the plug-ins and the critic n³ ships as one shared library, for n3.c_runtime
CC ?= gcc
BUILD ?= ../out/c-build
VECTORS ?= ../spec/vectors
WARNINGS := -std=c99 -Wall -Wextra -Wpedantic -Wshadow -Wstrict-prototypes -Wcast-qual -Wconversion -Werror
# A device's parts are read out of one block of memory, outside C99's strict aliasing rule (decision 68).
CODEGEN := -fno-strict-aliasing
CFLAGS ?= -O2
# The sanitised build also places guard bytes between a device's regions and checks them on every call. Its
# instrumentation makes GCC report shifts as sign conversions, so the other builds alone check those.
SANITIZE := -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all -DN3_DEVICE_GUARDS -Wno-sign-conversion
# The tests that call a device from a second thread (arithmetic.md, 16d) link the threads library, and run once more
# under the thread sanitiser, which fails the run on any race it sees.
THREADED := test_handoff
TSAN := -O1 -g -fsanitize=thread -pthread

PLUGINS := n3_plugins n3_reward
SOURCES := $(wildcard n3/src/*.c) $(wildcard ports/n3_port/*.c) $(foreach p,$(PLUGINS),$(wildcard $(p)/*.c))
HEADERS := $(wildcard n3/include/*.h n3/src/*.h ports/n3_port/*.h tests/*.h) $(foreach p,$(PLUGINS),$(wildcard $(p)/*.h))
INCLUDES := -In3/include -In3/src -Iports/n3_port $(addprefix -I,$(PLUGINS))
TESTS := $(patsubst tests/%.c,%,$(wildcard tests/test_*.c))

.PHONY: test lib lib-sanitised analyze fuzz size clean
test: $(foreach t,$(TESTS),$(BUILD)/$(t) $(BUILD)/$(t)_san) $(foreach t,$(THREADED),$(BUILD)/$(t)_tsan)
	@test -n "$(TESTS)" || { echo "test: there are no tests/test_*.c to run" >&2; exit 1; }
	@for t in $(TESTS); do $(BUILD)/$$t $(VECTORS) && $(BUILD)/$${t}_san $(VECTORS) || exit 1; done
	@for t in $(THREADED); do $(BUILD)/$${t}_tsan $(VECTORS) || exit 1; done

$(foreach t,$(THREADED),$(BUILD)/$(t) $(BUILD)/$(t)_san): THREADS := -pthread

$(BUILD)/%: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(CODEGEN) $(CFLAGS) $(THREADS) $(INCLUDES) -o $@ $< $(SOURCES)

$(BUILD)/%_san: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(CODEGEN) $(SANITIZE) $(THREADS) $(INCLUDES) -o $@ $< $(SOURCES)

$(BUILD)/%_tsan: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(CODEGEN) $(TSAN) $(INCLUDES) -o $@ $< $(SOURCES)

# The runtime, and the plug-ins and the critic n³ ships, as one shared library (no port: the caller keeps time), with
# what n3.c_runtime reads to declare it: the public headers preprocessed without the C library's, and their constants.
LIB := $(BUILD)/lib
API := printf '\#include "n3.h"\n\#include "n3_core.h"\n\#include "n3_plugins.h"\n\#include "n3_reward.h"\n'
lib: $(LIB)/libn3.so $(LIB)/n3_api.h $(LIB)/n3_defines.h

$(LIB)/libn3.so: $(SOURCES) $(HEADERS)
	@mkdir -p $(LIB)
	$(CC) $(WARNINGS) $(CODEGEN) $(CFLAGS) -fPIC -shared $(INCLUDES) -o $@ $(filter-out ports/%,$(SOURCES))

$(LIB)/n3_api.h: $(HEADERS)
	@mkdir -p $(LIB)/std && touch $(LIB)/std/stddef.h $(LIB)/std/stdint.h
	$(API) | $(CC) -E -P -nostdinc -I$(LIB)/std $(INCLUDES) -x c - > $@

$(LIB)/n3_defines.h: $(HEADERS)
	@mkdir -p $(LIB)
	$(API) | $(CC) -dM -E $(INCLUDES) -x c - | grep '^#define N3_' > $@

# The shared library under the sanitisers, for the Python tests (tools/test_sanitised.sh).
lib-sanitised:
	$(MAKE) lib LIB=$(BUILD)/lib-sanitised CFLAGS="$(SANITIZE)"

# GCC's static analyser over the runtime: any finding fails the target.
analyze:
	@for s in $(SOURCES); do $(CC) $(WARNINGS) $(CODEGEN) -fanalyzer -O1 $(INCLUDES) -c $$s -o /dev/null || exit 1; done
	@echo "analyze: no findings"

# A longer fuzzing campaign under the sanitisers, over several seeds (the test suite runs a short one).
FUZZ_SEEDS ?= 1 7 42 1234 99991
fuzz:
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(CODEGEN) $(SANITIZE) -DBUNDLE_MUTATIONS=20000 -DMESSAGE_MUTATIONS=60000 $(INCLUDES) \
		-o $(BUILD)/fuzz_long tests/test_robust.c $(SOURCES)
	@for seed in $(FUZZ_SEEDS); do $(BUILD)/fuzz_long $(VECTORS) $$seed || exit 1; done

# Code and constant bytes of the runtime on this machine (a first idea; the boards' compilers will differ).
size:
	@mkdir -p $(BUILD)/size
	@for s in $(SOURCES); do $(CC) $(WARNINGS) $(CODEGEN) -Os $(INCLUDES) -c $$s -o $(BUILD)/size/$$(basename $$s .c).o; done
	@size $(BUILD)/size/*.o

clean:
	rm -rf $(BUILD)
