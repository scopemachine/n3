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

SOURCES := $(wildcard src/*.c)
HEADERS := $(wildcard include/*.h src/*.h tests/*.h)
TESTS := $(patsubst tests/%.c,%,$(wildcard tests/test_*.c))

.PHONY: test size clean
test: $(foreach t,$(TESTS),$(BUILD)/$(t) $(BUILD)/$(t)_san)
	@for t in $(TESTS); do $(BUILD)/$$t $(VECTORS) && $(BUILD)/$${t}_san $(VECTORS) || exit 1; done

$(BUILD)/%: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(CFLAGS) -Iinclude -Isrc -o $@ $< $(SOURCES)

$(BUILD)/%_san: tests/%.c $(SOURCES) $(HEADERS)
	@mkdir -p $(BUILD)
	$(CC) $(WARNINGS) $(SANITIZE) -Iinclude -Isrc -o $@ $< $(SOURCES)

# Code and constant bytes of the runtime on this machine (a first idea; the boards' compilers will differ).
size:
	@mkdir -p $(BUILD)/size
	@for s in $(SOURCES); do $(CC) $(WARNINGS) -Os -Iinclude -Isrc -c $$s -o $(BUILD)/size/$$(basename $$s .c).o; done
	@size $(BUILD)/size/*.o

clean:
	rm -rf $(BUILD)
