# n3 C runtime: build the tests twice (optimised, and with the address and undefined-behaviour sanitisers) and
# run them against the golden vectors.
#
#   make -C c test          (inside the n3-env container; BUILD must be writable)
CC ?= gcc
BUILD ?= ../out/c-build
VECTORS ?= ../spec/vectors
WARNINGS := -std=c99 -Wall -Wextra -Wpedantic -Wshadow -Wstrict-prototypes -Wcast-qual -Werror
CFLAGS ?= -O2
SANITIZE := -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all

SOURCES := $(wildcard n3/src/*.c) $(wildcard port/n3_port/*.c) $(wildcard plugins/n3_plugins/*.c)
HEADERS := $(wildcard n3/include/*.h n3/src/*.h port/n3_port/*.h plugins/n3_plugins/*.h tests/*.h)
INCLUDES := -In3/include -In3/src -Iport/n3_port -Iplugins/n3_plugins
TESTS := $(patsubst tests/%.c,%,$(wildcard tests/test_*.c))

.PHONY: test analyze fuzz size clean
test: $(foreach t,$(TESTS),$(BUILD)/$(t) $(BUILD)/$(t)_san)
	@for t in $(TESTS); do $(BUILD)/$$t $(VECTORS) && $(BUILD)/$${t}_san $(VECTORS) || exit 1; done

$(BUILD)/%: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(CFLAGS) $(INCLUDES) -o $@ $< $(SOURCES)

$(BUILD)/%_san: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(SANITIZE) $(INCLUDES) -o $@ $< $(SOURCES)

# GCC's static analyser over the runtime (docs/robustness.md): any finding fails the target.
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
