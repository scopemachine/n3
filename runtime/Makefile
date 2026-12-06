# n3 C runtime: build the tests twice (optimised, and with the address and undefined-behaviour sanitisers) and
# run them against the golden vectors.
#
#   make -C runtime test    (inside the n3-env container; BUILD must be writable)
#   make -C runtime lib     the runtime and the plug-ins n³ ships as one shared library, for n3.c_runtime
CC ?= gcc
BUILD ?= ../out/c-build
VECTORS ?= ../spec/vectors
WARNINGS := -std=c99 -Wall -Wextra -Wpedantic -Wshadow -Wstrict-prototypes -Wcast-qual -Werror
CFLAGS ?= -O2
SANITIZE := -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all

PLUGINS := n3_plugins
SOURCES := $(wildcard n3/src/*.c) $(wildcard ports/n3_port/*.c) $(foreach p,$(PLUGINS),$(wildcard $(p)/*.c))
HEADERS := lib.limits.h $(wildcard n3/include/*.h n3/src/*.h ports/n3_port/*.h tests/*.h) $(foreach p,$(PLUGINS),$(wildcard $(p)/*.h))
INCLUDES := -In3/include -In3/src -Iports/n3_port $(addprefix -I,$(PLUGINS))
TESTS := $(patsubst tests/%.c,%,$(wildcard tests/test_*.c))

.PHONY: test test-limits lib analyze fuzz size clean
test: $(foreach t,$(TESTS),$(BUILD)/$(t) $(BUILD)/$(t)_san)
	@for t in $(TESTS); do $(BUILD)/$$t $(VECTORS) && $(BUILD)/$${t}_san $(VECTORS) || exit 1; done

$(BUILD)/%: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(CFLAGS) $(INCLUDES) -o $@ $< $(SOURCES)

$(BUILD)/%_san: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(SANITIZE) $(INCLUDES) -o $@ $< $(SOURCES)

# The runtime and the plug-ins n³ ships as one shared library (no port: the caller keeps time), with what n3.c_runtime
# reads to declare it: the public headers preprocessed without the C library's, and their constants. Its device limits
# hold any device a bundle can describe (bundle.md, 17), so the host runs every project (deployment.md, "A device's
# limits").
LIB := $(BUILD)/lib
LIB_LIMITS := -DN3_LIMITS='"$(CURDIR)/lib.limits.h"'
API := printf '\#include "n3.h"\n\#include "n3_plugins.h"\n'
lib: $(LIB)/libn3.so $(LIB)/n3_api.h $(LIB)/n3_defines.h

$(LIB)/libn3.so: $(SOURCES) $(HEADERS)
	@mkdir -p $(LIB)
	$(CC) $(WARNINGS) $(CFLAGS) $(LIB_LIMITS) -fPIC -shared $(INCLUDES) -o $@ $(filter-out ports/%,$(SOURCES))

$(LIB)/n3_api.h: $(HEADERS)
	@mkdir -p $(LIB)/std && touch $(LIB)/std/stddef.h $(LIB)/std/stdint.h
	$(API) | $(CC) -E -P -nostdinc -I$(LIB)/std $(LIB_LIMITS) $(INCLUDES) -x c - > $@

$(LIB)/n3_defines.h: $(HEADERS)
	@mkdir -p $(LIB)
	$(API) | $(CC) -dM -E $(LIB_LIMITS) $(INCLUDES) -x c - | grep '^#define N3_' > $@

# The tests again at the library's limits: the limits change how much a device holds, never what it computes, so every
# vector holds at both (decision 62).
LIMITS_BUILD := $(BUILD)/limits
test-limits: $(foreach t,$(TESTS),$(LIMITS_BUILD)/$(t))
	@for t in $(TESTS); do $(LIMITS_BUILD)/$$t $(VECTORS) || exit 1; done

$(LIMITS_BUILD)/%: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(LIMITS_BUILD)
	$(CC) $(WARNINGS) $(CFLAGS) $(LIB_LIMITS) $(INCLUDES) -o $@ $< $(SOURCES)

# GCC's static analyser over the runtime: any finding fails the target.
analyze:
	@for s in $(SOURCES); do $(CC) $(WARNINGS) -fanalyzer -O1 $(INCLUDES) -c $$s -o /dev/null || exit 1; done
	@echo "analyze: no findings"

# A longer fuzzing campaign under the sanitisers, over several seeds (the test suite runs a short one).
FUZZ_SEEDS ?= 1 7 42 1234 99991
fuzz:
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(SANITIZE) -DBUNDLE_MUTATIONS=20000 -DMESSAGE_MUTATIONS=60000 $(INCLUDES) \
		-o $(BUILD)/fuzz_long tests/test_robust.c $(SOURCES)
	@for seed in $(FUZZ_SEEDS); do $(BUILD)/fuzz_long $(VECTORS) $$seed || exit 1; done

# Code and constant bytes of the runtime on this machine (a first idea; the boards' compilers will differ).
size:
	@mkdir -p $(BUILD)/size
	@for s in $(SOURCES); do $(CC) $(WARNINGS) -Os $(INCLUDES) -c $$s -o $(BUILD)/size/$$(basename $$s .c).o; done
	@size $(BUILD)/size/*.o

clean:
	rm -rf $(BUILD)
