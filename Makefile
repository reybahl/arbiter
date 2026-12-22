CC = cc
CFLAGS = -O2 -std=c11 -Wall -Wextra -Wpedantic -Werror
arbiter: arbiter.c system.h
	$(CC) $(CFLAGS) -o $@ arbiter.c
bench/meter: bench/meter.c system.h
	$(CC) $(CFLAGS) -o $@ bench/meter.c
test: arbiter
	$(CC) $(CFLAGS) -o tests/policy tests/policy.c
	./tests/policy
	python3 tests/test.py
	python3 tests/test_benchmark_metadata.py
bench: arbiter bench/meter
	python3 bench/run.py
clean:
	rm -f arbiter bench/meter tests/policy bench/heavy/roundtrip
.PHONY: test bench clean

bench/heavy/roundtrip: bench/heavy/roundtrip.c system.h
	$(CC) $(CFLAGS) -o $@ $< -lz -pthread

.PHONY: heavy
heavy: arbiter bench/meter bench/heavy/roundtrip
	python3 bench/heavy/run.py

.PHONY: delta
delta: arbiter bench/meter bench/heavy/roundtrip
	python3 bench/v2/run_delta.py
