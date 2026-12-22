"""Shared measurements and formatting for the real-workload benchmark."""
import os
from pathlib import Path
import subprocess

BINARY = Path(__file__).resolve().parents[2] / 'arbiter'
GIB = 2**30
PAGE = os.sysconf('SC_PAGE_SIZE')


def command(*args, env=None):
    return subprocess.check_output(args, env=env, text=True, timeout=5).strip()


def snapshot():
    return dict(swap=command('sysctl', '-n', 'vm.swapusage'),
                pressure=int(command('sysctl', '-n', 'kern.memorystatus_vm_pressure_level')))


def quantile(values, q):
    xs = sorted(values)
    if not xs:
        raise ValueError('no measurement samples')
    index = (len(xs) - 1) * q
    i = int(index)
    return xs[i] + (index - i) * (xs[min(i + 1, len(xs) - 1)] - xs[i])


def pair(values):
    return [quantile(values, q) for q in (.5, .9)]


def fmt(values, precision=2):
    return ' / '.join(f'{value:.{precision}f}' for value in values)
