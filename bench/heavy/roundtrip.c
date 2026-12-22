// Regression test for independent compressed log shards. No disk-backed input,
// sleeps, empty reservations or load-dependent loops. Keep every shard until
// the cross-shard integrity pass has compared all original and restored bytes.
#define _DARWIN_C_SOURCE
#include "../../system.h"
#include <pthread.h>
#include <string.h>
#include <sys/resource.h>
#include <unistd.h>
#include <zlib.h>

enum { THREADS = 3 };
typedef struct {
    uint32_t time_ms, client, latency_us, bytes;
    uint16_t route, status, dc, verb;
    uint32_t tenant, seq;
} Event;
_Static_assert(sizeof(Event)==32, "unexpected record layout");
typedef struct {
    unsigned id;
    Event *events;
    unsigned char *zip, *copy;
    uLongf compressed;
} Shard;
static Shard shards[THREADS];
static uLong bytes;
static int level;
static unsigned seed;
static double started;
static void check(int ok, const char *what) {
    if (!ok) { fprintf(stderr, "failed: %s\n",what); exit(2); }
}
static uint32_t draw(uint32_t *state) {
    *state = *state * 1664525u + 1013904223u;
    return *state >> 8;
}
static void *pack(void *arg) {
    Shard *s = arg;
    uint32_t rng = 9137 + s->id + 311 * seed;
    s->events = malloc(bytes);
    s->compressed = compressBound(bytes);
    s->zip = malloc(s->compressed);
    check(s->events && s->zip,"allocate input");
    for (uint32_t i=0; i<bytes/sizeof(Event); i++) {
        Event *e = s->events+i;
        *e = (Event){i/8, draw(&rng)%100000, draw(&rng)%50000, draw(&rng)%65536,
                      draw(&rng)%128, draw(&rng)%20 ? 200 : 404,
                      s->id, draw(&rng)%4, draw(&rng)%1000, i};
    }
    check(compress2(s->zip,&s->compressed,(unsigned char*)s->events,bytes,level)==Z_OK,"compress");
    return NULL;
}
static void *restore(void *arg) {
    Shard *s = arg;
    uLongf size = bytes;
    s->copy = malloc(bytes);
    check(s->copy != NULL,"allocate output");
    // A bad Adler-32 trailer must be rejected, even after producing output.
    s->zip[s->compressed-1] ^= 1;
    check(uncompress(s->copy,&size,s->zip,s->compressed)==Z_DATA_ERROR,"corrupt stream accepted");
    s->zip[s->compressed-1] ^= 1;
    size=bytes;
    check(uncompress(s->copy,&size,s->zip,s->compressed)==Z_OK && size==bytes,"restore");
    return NULL;
}
static void *verify(void *arg) {
    Shard *s = arg;
    check(memcmp(s->copy,s->events,bytes)==0,"byte equality");
    check(crc32(0,s->copy,(uInt)bytes)==crc32(0,(Bytef *)s->events,(uInt)bytes),"CRC equality");
    return NULL;
}
static void phase(void *(*fn)(void *)) {
    pthread_t workers[THREADS];
    for (unsigned i=0; i<THREADS; i++) {
        shards[i].id=i;
        check(!pthread_create(workers+i,NULL,fn,shards+i),"create");
    }
    for (int i=0; i<THREADS; i++) check(!pthread_join(workers[i],NULL),"join");
}
static double seconds(struct timeval v) { return v.tv_sec + v.tv_usec/1e6; }
int main(int argc, char **argv) {
    alarm(75);
    started=now();
    if (argc!=3) return 2;
    int mb=atoi(argv[1]); level=atoi(argv[2]);
    check(mb>0 && mb<=300 && level>=1 && level<=9,"arguments");
    bytes=mb*MIB;
    seed=getenv("SHARD_SEED") ? (unsigned)atoi(getenv("SHARD_SEED")) : 1;
    phase(pack);
    double packed=now();
    phase(restore);
    double restored=now();
    phase(verify);
    uint64_t zipped=0;
    for (int i=0;i<THREADS;i++) zipped+=shards[i].compressed;
    struct rusage u;
    getrusage(RUSAGE_SELF,&u);
    printf("{\"pid\":%d,\"seed\":%u,\"started\":%.6f,\"duration\":%.6f,\"pack_s\":%.6f,\"restore_s\":%.6f,"
           "\"cpu_s\":%.6f,\"maxrss\":%ld,\"zip_bytes\":%llu,\"zlib\":\"%s\"}\n",getpid(),seed,
           started,now()-started,packed-started,restored-packed,seconds(u.ru_utime)+seconds(u.ru_stime),
           u.ru_maxrss,zipped,zlibVersion());
    return 0;
}
