CC = cc
WERROR ?=
CFLAGS = -Os -std=c11 -Wall -Wextra -Wpedantic $(WERROR)
PREFIX ?= $(HOME)/.local
HEADERS = system.h hooks.h dashboard.h learning.h worktree.h picker.h update.h

arbiter: arbiter.c $(HEADERS)
	$(CC) $(CFLAGS) -o $@ arbiter.c

install: arbiter
	install -d "$(DESTDIR)$(PREFIX)/bin"
	install -m 755 arbiter "$(DESTDIR)$(PREFIX)/bin/arbiter"

test: arbiter
	$(CC) $(CFLAGS) -o tests/policy tests/policy.c
	./tests/policy
	python3 tests/test.py
	python3 tests/release.py
	python3 tests/worktrees.py
	python3 tests/installer.py

sanitize:
	CC="$(CC)" sh tests/sanitize.sh

bench/meter: bench/meter.c system.h
	$(CC) $(CFLAGS) -o $@ bench/meter.c

bench: arbiter bench/meter
	python3 bench/real/run.py

clean:
	rm -f arbiter bench/meter tests/policy

.PHONY: install test sanitize bench clean

.PHONY: test-codex
test-codex:
	python3 tests/codex_smoke.py
