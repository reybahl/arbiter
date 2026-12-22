#define _DARWIN_C_SOURCE
#include "../system.h"
#include <libproc.h>
#include <poll.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;

// Sum instantaneous resident sizes down the driver's process tree. Shared
// pages can occur more than once. Exclude the driver, meter and probe.
static uint64_t rss(pid_t parent, int depth) {
    pid_t children[256] = {0};
    if (!depth) return 0;
    int n = proc_listchildpids(parent, children, sizeof children);
    uint64_t total = 0;
    for (int i=0; i<n && i<256 && children[i]>0; i++) {
        pid_t p = children[i];
        if (p == getpid()) continue;
        struct proc_taskinfo info;
        if (proc_pidinfo(p, PROC_PIDTASKINFO, 0, &info, sizeof info) == sizeof info) {
            total += info.pti_resident_size;
            total += rss(p, depth-1);
        }
    }
    return total;
}
int main(void) {
    struct pollfd end = {.fd=0, .events=POLLIN};
    pid_t root = getppid();
    double start = now();
    puts("seconds,rss,swap,pageins,pageouts,swapins,swapouts,pressure,probe_ms");
    double latency = 0;
    for (;;) {
        Sample s = sample();
        uint64_t bytes = rss(root, 12);
        printf("%.6f,%llu,%llu,%llu,%llu,%llu,%llu,%d,",now()-start,bytes,s.swap,
               s.pageins,s.pageouts,s.swapins,s.swapouts,s.pressure);
        printf("%.6f\n", latency);
        fflush(stdout);
        if (poll(&end,1,20)) {
            s = sample();
            printf("%.6f,0,%llu,%llu,%llu,%llu,%llu,%d,0\n",now()-start,s.swap,
                   s.pageins,s.pageouts,s.swapins,s.swapouts,s.pressure);
            break;
        }
        char *args[] = {"/usr/bin/true",NULL};
        pid_t p;
        double before = now();
        if (posix_spawn(&p,args[0],NULL,NULL,args,environ) || waitpid(p,NULL,0) != p) return 1;
        latency = (now()-before)*1000;
    }
    return 0;
}
