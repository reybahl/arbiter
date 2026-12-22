"""Paired cold launches in independent, initially empty daemon directories."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time
from report import pair, fmt

binary = Path(__file__).resolve().parents[1]/'arbiter'
def elapsed(command,env):
    start = time.perf_counter()
    sp.run(command,env=env,check=True,stdin=sp.DEVNULL,stdout=sp.DEVNULL)
    return (time.perf_counter()-start)*1000

def main():
    dest=Path(sys.argv[1])/'cold.json'
    pairs=[]
    with tempfile.TemporaryDirectory(dir='/tmp') as root:
        for i in range(31):
            env=dict(os.environ,ARBITER_HOME=f'{root}/d{i}',ARBITER_IDLE='1')
            direct=['/usr/bin/true']
            wrapped=[binary,'run','--',*direct]
            commands=[direct,wrapped] if i%2 else [wrapped,direct]
            times=[elapsed(cmd,env) for cmd in commands]
            pairs.append(times if i%2 else times[::-1])
            time.sleep(.12)
        time.sleep(1.1)
    with dest.open('x') as f:
        json.dump(pairs,f)
    print('Cold median / p90 ms',fmt(pair([b for a,b in pairs])),
          'added',fmt(pair([b-a for a,b in pairs])))
if __name__=='__main__':
    main()
