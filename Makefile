CC = cc
CFLAGS = -Os -std=c11 -Wall -Wextra -Wpedantic -Werror
PREFIX ?= $(HOME)/.local
HEADERS = system.h hooks.h dashboard.h learning.h worktree.h

arbiter: arbiter.c $(HEADERS)
	$(CC) $(CFLAGS) -o $@ arbiter.c

install: arbiter
	install -d "$(DESTDIR)$(PREFIX)/bin"
	install -m 755 arbiter "$(DESTDIR)$(PREFIX)/bin/arbiter"

test: arbiter
	$(CC) $(CFLAGS) -o tests/policy tests/policy.c
	./tests/policy
	python3 tests/test.py
	python3 tests/test_benchmark_metadata.py
	python3 tests/release.py
	python3 tests/worktrees.py
	python3 tests/installer.py

sanitize:
	CC="$(CC)" sh tests/sanitize.sh

bench/meter: bench/meter.c system.h
	$(CC) $(CFLAGS) -o $@ bench/meter.c

bench: arbiter bench/meter
	python3 bench/real/run.py

bench-small: arbiter bench/meter
	python3 bench/run.py

bench/heavy/roundtrip: bench/heavy/roundtrip.c system.h
	$(CC) $(CFLAGS) -o $@ $< -lz -pthread

heavy: arbiter bench/meter bench/heavy/roundtrip
	python3 bench/heavy/run.py

delta: arbiter bench/meter bench/heavy/roundtrip
	python3 bench/v2/run_delta.py

clean:
	rm -f arbiter bench/meter tests/policy bench/heavy/roundtrip

.PHONY: install test sanitize bench bench-small heavy delta clean

.PHONY: test-codex
test-codex:
	python3 tests/codex_smoke.py
