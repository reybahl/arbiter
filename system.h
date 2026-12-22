#ifndef ARBITER_SYSTEM_H
#define ARBITER_SYSTEM_H
#include <mach/mach.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/sysctl.h>
#include <time.h>

#define MIB (1024ULL * 1024)
static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec * 1e-9;
}
typedef struct {
    uint64_t total, swap_total, available, swap, pageins, pageouts, swapins, swapouts;
    unsigned ticks[CPU_STATE_MAX];
    int pressure, cores;
} Sample;

static inline Sample sample(void) {
    Sample s = {0};
    vm_statistics64_data_t vm;
    host_cpu_load_info_data_t cpu;
    struct xsw_usage swap;
    mach_msg_type_number_t v = HOST_VM_INFO64_COUNT, c = HOST_CPU_LOAD_INFO_COUNT;
    size_t len = sizeof(swap), n = sizeof(int), m = sizeof(s.total);
    mach_port_t h = mach_host_self();
    if (host_statistics64(h, HOST_VM_INFO64, (host_info64_t)&vm, &v) ||
        host_statistics(h, HOST_CPU_LOAD_INFO, (host_info_t)&cpu, &c) ||
        sysctlbyname("vm.swapusage", &swap, &len, NULL, 0) ||
        sysctlbyname("hw.memsize", &s.total, &m, NULL, 0) ||
        sysctlbyname("hw.logicalcpu", &s.cores, &n, NULL, 0)) {
        fprintf(stderr, "cannot read host counters\n");
        exit(1);
    }
    mach_port_deallocate(mach_task_self(), h);
    if (sysctlbyname("kern.memorystatus_vm_pressure_level", &s.pressure, &n, NULL, 0))
        s.pressure = 1;
    // Free pages include speculative pages. Discount inactive file cache.
    uint64_t cache = vm.inactive_count < vm.external_page_count ?
                     vm.inactive_count : vm.external_page_count;
    s.available = (vm.free_count + cache * 3 / 4) * vm_kernel_page_size;
    s.pageins = vm.pageins; s.pageouts = vm.pageouts;
    s.swapins = vm.swapins; s.swapouts = vm.swapouts;
    s.swap_total = swap.xsu_total;
    s.swap = swap.xsu_used;
    for (int i = 0; i < CPU_STATE_MAX; i++) s.ticks[i] = cpu.cpu_ticks[i];
    return s;
}
#endif
