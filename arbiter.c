#define _DARWIN_C_SOURCE
#include "system.h"
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <libproc.h>
#include <math.h>
#include <removefile.h>
#include <signal.h>
#include <stdbool.h>
#include <string.h>
#include <sys/event.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>
#include <poll.h>
#include <termios.h>
#include <sys/ioctl.h>

#define MAX_JOBS 100
#define MAX_PROFILES 256
#define VERSION 2
#define DIE(s) do { perror(s); exit(125); } while (0)
#define EACH(j) for (Job *j = jobs; j < jobs + MAX_JOBS; ++j)
enum { FREE, NEW, QUEUED, RUNNING, FOLLOW };
enum { RUN=1, START, DONE, TOP, PING, STATS };
typedef uint64_t Key;
typedef struct {
    unsigned version, op;
    Key agent, profile, lock, merge;
    int weight, group, preempt, pid, status, policy, preferred;
    double cpu, wall;
    uint64_t rss;
    char name[80];
} Request;
typedef struct {
    int port, status, weight, ram;
    char dir[64];
} Reply;
typedef struct {
    int fd, state, skips;
    size_t bytes;
    double entered, began, resume, registered, stable_since;
    uint64_t predicted, live, observed, anchor;
    bool cold;
    Request input, req;
    Reply grant;
} Job;
typedef struct {
    Key key;
    uint64_t count;
    double rss, cpu, wall;
} Profile;
static Job jobs[MAX_JOBS];
static Profile profiles[MAX_PROFILES];
static char root[PATH_MAX], sockpath[sizeof(((struct sockaddr_un *)0)->sun_path)];
static int queuefd, idle = 30, stops, merges;
static Sample host;
static double busy, swap_rate, next_stop;
static int budget, memory;
static unsigned long started_jobs, redirects;
static uint64_t max_deferred;
static int last_policy;
static void path(char *out, size_t size, const char *dir, const char *name) {
    if (snprintf(out, size, "%s/%s", dir, name) >= (int)size) {
        fprintf(stderr, "path too long: %s/%s\n", dir, name); exit(125);
    }
}
static Key hash(Key h, const char *s) {
    if (!h) h = 14695981039346656037ULL;
    do { h = (h ^ (unsigned char)*s) * 1099511628211ULL; } while (*s++);
    return h;
}
static Profile *profile(Key k, bool create) {
    if (!k) return NULL;
    Profile *slot = profiles + k % MAX_PROFILES;
    for (int i = 0; i < MAX_PROFILES; i++) {
        if (profiles[i].key == k) return &profiles[i];
        if (!profiles[i].key) { slot = &profiles[i]; break; }
    }
    if (!create) return NULL;
    *slot = (Profile){.key=k};
    return slot;
}
static void database(bool save, int output) {
    char file[PATH_MAX], tmp[PATH_MAX];
    path(file, sizeof file, root, "profiles.tsv");
    path(tmp, sizeof tmp, root, "profiles.tmp");
    int dupfd = output >= 0 ? dup(output) : -1;
    FILE *f = output >= 0 ? (dupfd >= 0 ? fdopen(dupfd, "w") : NULL)
                          : fopen(save ? tmp : file, save ? "w" : "r");
    if (!f) { if (dupfd >= 0) close(dupfd); return; }
    if (save) {
        for (Profile *p = profiles; p < profiles + MAX_PROFILES; p++) if (p->key)
            fprintf(f, "%016llx\t%llu\t%.0f\t%.6f\t%.6f\n", p->key, p->count, p->rss, p->cpu, p->wall);
    } else {
        Profile p;
        while (fscanf(f, "%llx%llu%lf%lf%lf", &p.key, &p.count, &p.rss, &p.cpu, &p.wall) == 5)
            if (p.key && isfinite(p.rss) && isfinite(p.cpu) && isfinite(p.wall) &&
                p.rss >= 0 && p.rss < 0x1p64 && p.cpu >= 0 && p.wall > 0)
                *profile(p.key, true) = p;
    }
    bool ok = !ferror(f);
    if (!fclose(f) && ok && save && output < 0) rename(tmp, file);
}
static void learn(Request *r, Request *d) {
    if (d->status || d->wall <= 0 || !d->rss) return;
    Profile *p = profile(r->profile, true);
    if (!p) return;
    double a = p->count++ ? .35 : 1;
    p->wall += a * (d->wall - p->wall);
    p->cpu += a * (d->cpu - p->cpu);
    p->rss = d->rss > p->rss ? d->rss : .9*p->rss + .1*d->rss;
    database(true, -1);
}
enum { BUFFER_MIB = 64 };
static int charge(uint64_t predicted, uint64_t live) {
    uint64_t delta = predicted > live ? predicted-live : 0;
    uint64_t mib = delta / MIB + (delta % MIB != 0);
    if (mib > (uint64_t)(INT_MAX - BUFFER_MIB)) return INT_MAX;
    return BUFFER_MIB + (int)mib;
}
static void cost(Job *j) {
    int w = j->req.weight;
    Profile *p = profile(j->req.profile, false);
    j->cold = !p || p->wall <= .01 || p->rss <= 0;
    if (j->cold) {
        // A promoted command can carry its first sample before the daemon
        // has an admission profile for this directory and argv.
        if (j->req.rss>=128*MIB) {
            j->predicted=j->req.rss;
            j->cold=false;
        } else j->predicted = (w == 4 ? 1024 : w == 2 ? 384 : 128) * MIB;
    } else {
        double ratio = p->cpu / p->wall;
        if (!isfinite(ratio) || ratio < 0) ratio = 0;
        w = ratio > host.cores ? host.cores : (int)(ratio + .8);
        if (w < 1) w = 1;
        j->predicted = (uint64_t)p->rss;
    }
    j->grant.weight = w;
    j->grant.ram = charge(j->predicted,0);
}
// Bounded walk. Missing children give less credit, never reuse a stale reading.
static uint64_t live_tree(pid_t pid, int depth) {
    struct proc_taskinfo info;
    if (pid <= 1 || !depth ||
        proc_pidinfo(pid,PROC_PIDTASKINFO,0,&info,sizeof info) != sizeof info) return 0;
    uint64_t rss = info.pti_resident_size;
    pid_t children[128] = {0};
    int n = proc_listchildpids(pid,children,sizeof children);
    for (int i=0; i<n && i<128 && children[i]>1; i++)
        rss += live_tree(children[i],depth-1);
    return rss;
}
static void observe(Job *j, uint64_t live, double t) {
    j->live = live;
    if (live > j->observed) j->observed = live;
    uint64_t diff = live > j->anchor ? live-j->anchor : j->anchor-live;
    if (!live || !j->stable_since || diff > 8*MIB) {
        j->stable_since = live ? t : 0;
        j->anchor = live;
    }
}
static int remaining(const Job *j, double t) {
    // Credit nothing before START, on a failed reading, or during the ramp.
    uint64_t peak = j->predicted;
    if (j->observed > peak) peak = j->observed;
    if (!j->registered || t-j->registered < .250 || !j->live)
        return charge(peak,0);
    if (j->cold && j->stable_since && t-j->stable_since >= .5) {
        // Trim a prior only after an RSS plateau. Restore it on renewed growth.
        uint64_t estimate = j->observed + j->observed/4;
        if (estimate < 256*MIB) estimate = 256*MIB;
        if (estimate < peak) peak = estimate;
    }
    return charge(peak,j->live);
}
static void headroom(void) {
    static Sample prev;
    static double last;
    double t = now();
    EACH(j) if (j->state == RUNNING)
        observe(j,live_tree(j->req.pid,12),t);
    host = sample();
    if (!last || t-last >= .08) {
        if (last) {
            uint64_t all = 0, unused = host.ticks[CPU_STATE_IDLE] - prev.ticks[CPU_STATE_IDLE];
            for (int i = 0; i < CPU_STATE_MAX; i++) all += host.ticks[i]-prev.ticks[i];
            if (all) busy = 1. - (double)unused/all;
            swap_rate = host.swapouts >= prev.swapouts
                ? (double)(host.swapouts - prev.swapouts) * vm_kernel_page_size / MIB / (t - last)
                : 0;
        }
        prev = host; last = t;
    }
    budget = host.cores > 2 ? host.cores-1 : 1;
    if (busy > .90) budget = (budget+1)/2;
    memory = (int)(host.available / MIB) - 384;
    if (swap_rate > 8) memory /= 2;
    else if (host.pressure > 1 && memory > 0) memory = memory * 3 / 4;
    if (host.pressure >= 4 || swap_rate > 64) memory = 0;
}
static int port(int preferred) {
    if (preferred) {
        bool busy_port = false;
        EACH(j) if (j->state == RUNNING && j->grant.port == preferred) busy_port=true;
        if (!busy_port) {
            int fd=socket(AF_INET,SOCK_STREAM,0);
            if (fd<0) return -1;
            int reuse=1;
            setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&reuse,sizeof reuse);
            struct sockaddr_in a={.sin_family=AF_INET,.sin_addr.s_addr=htonl(INADDR_LOOPBACK),
                                  .sin_port=htons((uint16_t)preferred)};
            int err=bind(fd,(void *)&a,sizeof a) ? errno : 0;
            close(fd);
            if (!err) return preferred;
            if (err!=EADDRINUSE) return -1;
        }
        redirects++;
    }
    for (int n = 0; n < 64; n++) {
        int fd = socket(AF_INET, SOCK_STREAM, 0);
        struct sockaddr_in a = {.sin_family=AF_INET, .sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
        socklen_t len = sizeof a;
        if (fd < 0) return -1;
        int failed = bind(fd, (void *)&a, len) || getsockname(fd, (void *)&a, &len);
        close(fd);
        if (failed) return -1;
        int p = ntohs(a.sin_port);
        EACH(j) if (j->state == RUNNING && j->grant.port == p) p = 0;
        if (p) return p;
    }
    return -1;
}
static bool reply(Job *j, int status) {
    j->grant.status = status;
    return write(j->fd, &j->grant, sizeof(Reply)) == sizeof(Reply);
}
static void release(Job *j, int status) {
    if (j->state == RUNNING) {
        if (j->resume && j->req.pid > 1) kill(-j->req.pid, SIGCONT);
        if (j->grant.dir[0]) removefile(j->grant.dir, NULL, REMOVEFILE_RECURSIVE);
    }
    if (j->state == RUNNING || j->state == QUEUED) {
        EACH(f) if (f->state == FOLLOW && f->req.merge == j->req.merge) {
            reply(f, status); close(f->fd); *f = (Job){0};
        }
    }
    close(j->fd); *j = (Job){0};
}
static void preempt(int active) {
    double t = now();
    Job *victim = NULL;
    EACH(j) if (j->state == RUNNING && j->req.pid > 1) {
        if (j->resume) {
            if (t < j->resume && active > 1) return;
            kill(-j->req.pid, SIGCONT); j->resume = 0;
            next_stop = t + .6; return;
        }
        if (j->req.preempt && j->req.group && !j->req.lock &&
            (!victim || j->req.weight > victim->req.weight ||
             (j->req.weight == victim->req.weight && j->began > victim->began)))
            victim = j;
    }
    if (active > 1 && victim && t >= next_stop &&
        (busy >= .85 || host.pressure > 1 || swap_rate > 8) &&
        !kill(-victim->req.pid, SIGSTOP)) {
        victim->resume = t + .15; stops++;
    }
}
static bool blocked(Job *j) {
    if (j->req.lock) EACH(k)
        if (k->state == RUNNING && k->req.lock == j->req.lock) return true;
    return false;
}
// A fixed-cap lease also constrains later arrivals in the same daemon.
static bool fits(Job *j, int active, int cap, int64_t cpu, int64_t ram) {
    if (!active) return true;
    if (active >= cap) return false;
    if (j->req.policy) return active < j->req.policy;
    return cpu+j->grant.weight <= budget && ram+j->grant.ram <= memory;
}
static void admit(void) {
    int active = 0, cap = MAX_JOBS;
    int64_t cpu = 0, ram = 0;
    double t = now();
    EACH(j) if (j->state == RUNNING) {
        if (j->req.policy && j->req.policy<cap) cap=j->req.policy;
        active++; cpu += j->grant.weight; ram += remaining(j,t);
    }
    preempt(active);
    if (host.pressure >= 4 || swap_rate > 64) return;
    for (;;) {
        Job *best = NULL, *old = NULL;
        int fewest = INT_MAX;
        EACH(j) if (j->state == QUEUED && !blocked(j)) {
            cost(j);
            if (!old || j->entered < old->entered) old = j;
            if (!fits(j,active,cap,cpu,ram)) continue;
            int count = 0;
            EACH(k) if (k->state == RUNNING && k->req.agent == j->req.agent) count++;
            if (count < fewest || (count == fewest && j->entered < best->entered)) {
                best = j; fewest = count;
            }
        }
        // Reserve the next slot for the oldest after three bypasses, even if
        // that means draining all workers to fit an oversize request.
        if (old && (old->skips >= 3 || now()-old->entered >= 2)) {
            if (!fits(old,active,cap,cpu,ram)) return;
            best = old;
        }
        if (!best) return;
        EACH(k) if (k->state == QUEUED && k->entered < best->entered) k->skips++;
        best->grant.port = port(best->req.preferred);
        strcpy(best->grant.dir, "/tmp/arbiter.XXXXXXXX");
        if (best->grant.port < 0 || !mkdtemp(best->grant.dir)) {
            reply(best, 125); release(best, 125); continue;
        }
        best->state = RUNNING; best->began = now();
        if (!reply(best, 0)) { release(best, 125); continue; }
        if (best->req.policy && best->req.policy<cap) cap=best->req.policy;
        active++; cpu += best->grant.weight; ram += best->grant.ram;
    }
}
static void schedule(void) {
    admit();
    uint64_t queued=0;
    EACH(j) if (j->state==QUEUED) {
        if (!j->predicted) cost(j);
        queued+=j->predicted;
    }
    if (queued>max_deferred) max_deferred=queued;
}
static int connect_daemon(void);
static void send_request(int fd, Request r);
#include "dashboard.h"

static void handle(Job *j) {
    Request *r = &j->input;
    ssize_t n = read(j->fd, (char *)r+j->bytes, sizeof(*r)-j->bytes);
    if (n < 0 && (errno == EAGAIN || errno == EINTR)) return;
    if (n <= 0) {
        // The wrapper was killed before reporting wait4. A non-TTY group
        // belongs exclusively to this lease.
        if (j->state == RUNNING && j->req.pid > 1)
            kill(j->req.group ? -j->req.pid : j->req.pid, SIGKILL);
        release(j, 125); return;
    }
    j->bytes += n;
    if (j->bytes < sizeof(*r)) return;
    j->bytes = 0;
    if (r->version != VERSION) { release(j, 125); return; }
    if (j->state == NEW) {
        if (r->op == RUN) {
            r->name[sizeof r->name-1] = 0;
            for (char *p=r->name; *p; p++)
                if ((unsigned char)*p<32 || (unsigned char)*p>126) *p='?';
            r->pid = 0;
            j->req = *r; j->entered = now(); j->state = QUEUED;
            if (r->merge) EACH(k) if (k != j && (k->state == RUNNING || k->state == QUEUED)
                                     && k->req.merge == r->merge) {
                j->state = FOLLOW; merges++; break;
            }
            return;
        }
        if (r->op == TOP || r->op == STATS) {
            fcntl(j->fd, F_SETFL, 0);
            struct timeval tv = {.tv_usec = 500000};
            setsockopt(j->fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
        }
        if (r->op == TOP) { headroom(); snapshot(j->fd,r); }
        if (r->op == STATS) database(true, j->fd);
        if (r->op == PING) reply(j, 0);
    } else if (j->state == RUNNING && r->op == START && r->pid > 1 && !j->req.pid) {
        j->req.pid = r->pid; j->registered = now();
        started_jobs++; last_policy=j->req.policy;
        if (reply(j, 0)) return;
    } else if (j->state == RUNNING && r->op == DONE) {
        if (j->observed > r->rss) r->rss = j->observed;
        learn(&j->req, r);
        release(j, r->status); return;
    }
    release(j, 125);
}
static void watch(int fd, Job *j) {
    struct kevent ev;
    EV_SET(&ev, fd, EVFILT_READ, EV_ADD, 0, 0, j);
    if (kevent(queuefd, &ev, 1, NULL, 0, NULL) < 0) DIE("kevent");
}
static bool accept_client(int listener) {
    int fd = accept(listener, NULL, NULL);
    if (fd < 0) return false;
    Job *slot = NULL;
    EACH(j) if (!j->state) { slot = j; break; }
    if (!slot) { close(fd); return false; }
    *slot = (Job){.fd=fd, .state=NEW};
    fcntl(fd, F_SETFL, O_NONBLOCK);
    watch(fd, slot);
    return true;
}
static void serve(int listener) {
    signal(SIGPIPE, SIG_IGN);
    fcntl(listener, F_SETFL, O_NONBLOCK);
    queuefd = kqueue();
    if (queuefd < 0) DIE("kqueue");
    database(false, -1);
    watch(listener, NULL);
    headroom();
    double deadline = now()+idle;
    bool unlinked = false;
    for (;;) {
        bool any = false, timed = false;
        EACH(j) if (j->state) {
            any = true;
            if ((j->state == QUEUED && !blocked(j)) ||
                (j->state == RUNNING && j->req.preempt && j->req.group && !j->req.lock))
                timed = true;
        }
        double delay = any ? .15 : deadline-now();
        if (!any && unlinked) break;
        if (!any && delay <= 0) {
            char lfile[PATH_MAX];
            path(lfile, sizeof lfile, root, "arbiter.lock");
            int lock = open(lfile, O_CREAT|O_RDWR, 0600);
            if (lock < 0 || flock(lock, LOCK_EX|LOCK_NB)) {
                if (lock >= 0) close(lock);
                deadline = now()+idle;
                continue;
            }
            if (accept_client(listener)) {
                close(lock);
                deadline = now()+idle;
                continue;
            }
            unlink(sockpath);
            unlinked = true;
            bool accepted = false;
            while (accept_client(listener)) accepted = true;
            close(listener);
            close(lock);
            if (!accepted) break;
            continue;
        }
        struct timespec wait = {(time_t)delay, (long)((delay-(time_t)delay)*1e9)};
        struct kevent ev;
        int n = kevent(queuefd, NULL, 0, &ev, 1, any && !timed ? NULL : &wait);
        if (n < 0) { if (errno == EINTR) continue; DIE("kevent"); }
        if (n) {
            deadline = now()+idle;
            if (ev.udata) handle(ev.udata);
            else {
                accept_client(listener);
                continue;
            }
        }
        headroom(); schedule();
    }
    if (!unlinked) unlink(sockpath);
    _exit(0);
}
static void directory(const char *p) {
    if (mkdir(p, 0700) && errno != EEXIST) DIE(p);
}
static void init(void) {
    const char *custom = getenv("ARBITER_HOME"), *home = getenv("HOME");
    if (custom) {
        if (*custom != '/' || strlcpy(root, custom, sizeof root) >= sizeof root) {
            fprintf(stderr, "ARBITER_HOME must be a short absolute path\n"); exit(125);
        }
    }
    else {
        if (!home) { fprintf(stderr,"HOME required\n"); exit(125); }
        char local[PATH_MAX];
        path(local, sizeof local, home, ".local"); directory(local);
        path(root, sizeof root, local, "run");
    }
    directory(root);
    struct stat st;
    if (lstat(root, &st) || !S_ISDIR(st.st_mode) || st.st_uid != getuid() || (st.st_mode & 0022)) {
        fprintf(stderr, "use a private ARBITER_HOME directory\n"); exit(125);
    }
    path(sockpath, sizeof sockpath, root, "arbiter.sock");
    const char *v = getenv("ARBITER_IDLE");
    if (v) {
        char *end;
        long n = strtol(v, &end, 10);
        if (!*end && n > 0 && n <= 86400) idle = (int)n;
    }
}
static int dial(struct sockaddr_un *a) {
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) DIE("socket");
    if (!connect(fd, (void *)a, sizeof *a)) {
        int val = 1;
        setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &val, sizeof val);
        return fd;
    }
    int err = errno; close(fd); errno = err; return -1;
}
static int connect_daemon(void) {
    struct sockaddr_un a = {.sun_family=AF_UNIX};
    strcpy(a.sun_path, sockpath);
    int fd = dial(&a);
    if (fd >= 0) return fd;
    char file[PATH_MAX];
    path(file, sizeof file, root, "arbiter.lock");
    int lock = open(file, O_CREAT|O_RDWR, 0600);
    if (lock < 0 || flock(lock, LOCK_EX)) DIE("launch lock");
    fd = dial(&a);
    if (fd < 0) {
        if (errno != ECONNREFUSED && errno != ENOENT) DIE("connect");
        struct stat st;
        if (!lstat(sockpath, &st) && S_ISSOCK(st.st_mode)) unlink(sockpath);
        int listener = socket(AF_UNIX, SOCK_STREAM, 0);
        if (listener < 0) DIE("listen socket");
        // A caller may have closed one or more standard descriptors.
        if (listener < 3) {
            int moved = fcntl(listener, F_DUPFD, 3);
            if (moved < 0) DIE("move listen socket");
            close(listener);
            listener = moved;
        }
        mode_t mask = umask(077);
        if (bind(listener, (void *)&a, sizeof a) || listen(listener, 64)) DIE("listen");
        pid_t p = fork();
        if (p < 0) DIE("fork");
        if (!p) {
            close(lock);
            if (setsid() < 0 || chdir("/") < 0) _exit(125);
            int null = open("/dev/null", O_RDWR);
            if (null < 0) _exit(125);
            for (int i = 0; i < 3; i++)
                if (dup2(null, i) < 0) _exit(125);
            if (null > 2) close(null);
            int size = proc_pidinfo(getpid(), PROC_PIDLISTFDS, 0, NULL, 0);
            if (size > 0) {
                struct proc_fdinfo *list = malloc(size);
                if (!list) _exit(125);
                int bytes = proc_pidinfo(getpid(), PROC_PIDLISTFDS, 0, list, size);
                for (int i=0; i < bytes/(int)sizeof(*list); i++) {
                    int other = list[i].proc_fd;
                    if (other > 2 && other != listener) close(other);
                }
                free(list);
            }
            serve(listener);
        }
        umask(mask); close(listener);
        fd = dial(&a);
        if (fd < 0) DIE("connect");
    }
    close(lock);
    return fd;
}
static void send_request(int fd, Request r) {
    r.version = VERSION;
    if (write(fd, &r, sizeof r) != sizeof r) DIE("send");
}
static Reply receive(int fd) {
    Reply b;
    if (recv(fd, &b, sizeof b, MSG_WAITALL) != sizeof b) {
        fprintf(stderr, "arbiter disconnected\n"); exit(125);
    }
    return b;
}
static volatile sig_atomic_t target;
static void forward(int sig) {
    int saved = errno;
    if (target) kill(target, sig);
    errno = saved;
}
static double secs(struct timeval tv) { return tv.tv_sec + tv.tv_usec*1e-6; }
static const char *base(const char *p) {
    const char *q = strrchr(p, '/'); return q ? q+1 : p;
}
#include "worktree.h"
#include "learning.h"

static int run(Request r, char **cmd, bool automatic) {
    int fd = connect_daemon();
    send_request(fd, r);
    Reply b = receive(fd);
    if (!b.port || b.status) return b.status;
    char portstr[16], sock[128];
    snprintf(portstr, sizeof portstr, "%d", b.port);
    path(sock, sizeof sock, b.dir, "job.sock");
    setenv("PORT", portstr, !automatic); setenv("TMPDIR", b.dir, 1);
    setenv("ARBITER_SOCKET", sock, 1); setenv("ARBITER_ACTIVE", "1", 1);
    int gate[2];
    if (pipe(gate)) DIE("pipe");
    double t = now();
    pid_t p = fork();
    if (p < 0) DIE("fork");
    if (!p) {
        close(fd); close(gate[1]);
        char ok;
        if (read(gate[0], &ok, 1) != 1) _exit(125);
        close(gate[0]);
        execvp(cmd[0], cmd);
        perror(cmd[0]); _exit(127);
    }
    close(gate[0]);
    if (r.group && setpgid(p, p)) DIE("setpgid");
    send_request(fd, (Request){.op=START, .pid=p});
    receive(fd);
    if (write(gate[1], "!", 1) != 1) DIE("gate");
    close(gate[1]);
    target = r.group ? -p : p;
    signal(SIGINT, forward); signal(SIGTERM, forward); signal(SIGHUP, forward);
    Request done=collect(p,t);
    done.version = VERSION;
    if (write(fd, &done, sizeof done) != sizeof done)
        removefile(b.dir, NULL, REMOVEFILE_RECURSIVE);
    close(fd);
    if (automatic && (!done.status || expensive(done.rss,done.cpu)))
        history(r.profile,&done);
    return done.status;
}
#include "hooks.h"
static const char *names[] = {"cargo","tsc","pytest","next","npm","pnpm","bun",NULL};
static bool shim(const char *name) {
    if (!strcmp(name,"arbiter")) return false;
    char bin[PATH_MAX];
    return proc_pidpath(getpid(),bin,sizeof bin)>0 && strcmp(base(bin),name)!=0;
}
static void install(char **tools) {
    char dir[PATH_MAX], file[PATH_MAX], bin[PATH_MAX];
    if (proc_pidpath(getpid(), bin, sizeof bin) <= 0) DIE("executable");
    path(dir,sizeof dir,root,"shims"); directory(dir);
    for (int i = 0; tools ? tools[i]!=NULL : names[i]!=NULL; i++) {
        const char *tool=tools ? tools[i] : names[i];
        if (!*tool || strchr(tool,'/') || !strcmp(tool,".") || !strcmp(tool,"..") ||
            !strcmp(tool,"arbiter") || tool[0]=='-') {
            fprintf(stderr,"expected an executable name, got %s\n",tool); exit(2);
        }
        path(file,sizeof file,dir,tool);
        if (symlink(bin,file)) {
            char dest[PATH_MAX];
            ssize_t n = readlink(file, dest, sizeof dest);
            if (n != (ssize_t)strlen(bin) || memcmp(dest,bin,n)) DIE(file);
        }
    }
    char *q=quoted(dir,'\'');
    printf("export PATH=%s:\"$PATH\"\n",q);
    free(q);
}
static void unshim(char **args) {
    const char *env_path = getenv("PATH");
    char *paths = strdup(env_path ? env_path : ""), *s = paths, *part;
    if (!paths) DIE("PATH");
    char *out = calloc(strlen(paths)+2, 1);
    if (!out) DIE("PATH");
    struct stat me, other;
    char bin[PATH_MAX], file[PATH_MAX];
    if (proc_pidpath(getpid(),bin,sizeof bin) <= 0 || stat(bin,&me)) DIE("executable");
    while ((part = strsep(&s,":"))) {
        path(file,sizeof file,*part ? part : ".",base(args[0]));
        if (!stat(file,&other) && me.st_dev == other.st_dev && me.st_ino == other.st_ino) continue;
        if (*out) strcat(out,":");
        strcat(out,part);
    }
    setenv("PATH",out,1); args[0] = (char *)base(args[0]);
    free(out); free(paths);
    bool skip=false;
    for (int i=1;args[i];i++) if (interactive_flag(args[i])) skip=true;
    if (skip || bypass()) {
        execvp(args[0],args); DIE(args[0]);
    }
}
static Key location(const char *s) {
    char buf[PATH_MAX], cwd[PATH_MAX];
    if (realpath(s,buf)) return hash(0,buf);
    // Keep a not-yet-created target stable across the first install.
    const char *slash = strrchr(s, '/');
    if (slash && slash != s && (size_t)(slash-s) < sizeof cwd) {
        memcpy(cwd,s,slash-s); cwd[slash-s]=0;
        char parent[PATH_MAX];
        if (realpath(cwd,parent)) {
            path(buf,sizeof buf,parent,slash+1);
            return hash(0,buf);
        }
    }
    if (*s == '/') return hash(0,s);
    if (!getcwd(cwd,sizeof cwd)) DIE("cwd");
    path(buf,sizeof buf,cwd,s);
    return hash(0,buf);
}
#include "update.h"

static int usage(void) {
    fprintf(stderr,"arbiter run [--policy=fixed:2|fixed:3|adaptive] [--port=N] [--class=heavy|medium|light] [--agent=ID] [--lock=PATH] [--coalesce=KEY] [--preempt] -- CMD ...\n"
                   "arbiter top [--once] | update [--check] | shims install [tools...] | profiles | ping [N]\narbiter hook install|uninstall|status [claude|codex|opencode|cursor|antigravity]\narbiter explain -- CMD ...\n");
    return 2;
}
int main(int argc, char **argv) {
    if (argc < 1 || !argv[0]) return usage();
    bool wrapped = shim(base(argv[0]));
    if (!wrapped && argc==2 && !strcmp(argv[1],"--version")) { puts("arbiter 0.3.0"); return 0; }
    if (!wrapped && argc==2 && (!strcmp(argv[1],"--help") || !strcmp(argv[1],"-h"))) {
        usage(); return 0;
    }
    if (!wrapped && argc>1 && !strcmp(argv[1],"update")) {
        if (argc==2) return update_binary(false);
        if (argc==3 && !strcmp(argv[2],"--check")) return update_binary(true);
        return usage();
    }
    if (wrapped) unshim(argv);
    if (!wrapped && argc>1 && !strcmp(argv[1],"hook")) {
        int status=hook_cli(argc,argv);
        return status==2 ? usage() : status;
    }
    const char *global_policy=NULL;
    if (!wrapped && argc>=3 && !strncmp(argv[1],"--policy=",9)) {
        global_policy=argv[1]+9; argc--; argv++;
    }
    init();
    if (!wrapped && argc < 2) return usage();
    bool explain=!wrapped && !strcmp(argv[1],"explain");
    if (!wrapped && !explain && strcmp(argv[1],"run")) {
        if (global_policy) return usage();
        if (!strcmp(argv[1],"shims") && argc >= 3 && !strcmp(argv[2],"install")) { install(argc>3 ? argv+3 : NULL); return 0; }
        int op = !strcmp(argv[1],"top") ? TOP : !strcmp(argv[1],"ping") ? PING :
                 !strcmp(argv[1],"profiles") ? STATS : 0;
        if (!op || argc>3 || (op==STATS && argc>2) ||
            (op==TOP && argc==3 && strcmp(argv[2],"--once"))) return usage();
        if (op==TOP && argc==2 && isatty(0) && isatty(1) &&
            (!getenv("TERM") || strcmp(getenv("TERM"),"dumb"))) return dashboard();
        int n = op == PING && argc == 3 ? atoi(argv[2]) : 1;
        double t = now();
        for (int i = 0; i < n; i++) {
            int fd = connect_daemon();
            send_request(fd,(Request){.op=op});
            if (op == PING) receive(fd);
            else {
                char buf[4096]; ssize_t len;
                while ((len = read(fd,buf,sizeof buf)) > 0) fwrite(buf,1,len,stdout);
                fflush(stdout);
            }
            close(fd);
        }
        if (op == PING && n > 0) printf("%.3f us/rpc\n",1e6*(now()-t)/n);
        return 0;
    }
    bool automatic=wrapped;
    const char *policy=global_policy ? global_policy : getenv("ARBITER_POLICY");
    const char *lock = NULL, *merge = NULL, *agent = getenv("ARBITER_AGENT");
    Request r = {.op=RUN, .group=!isatty(0) && !isatty(1) && !isatty(2)};
    int i = 0;
    if (!wrapped) {
        for (i=2; i<argc && strcmp(argv[i],"--"); i++) {
            char *v = argv[i];
            if (!strcmp(v,"--auto")) automatic=true;
            else if (!strncmp(v,"--policy=",9)) policy=v+9;
            else if (!strncmp(v,"--port=",7)) {
                char *end;
                long value=strtol(v+7,&end,10);
                if (*end || value<1 || value>65535) return usage();
                r.preferred=(int)value;
            }
            else if (!strcmp(v,"--class=heavy")) r.weight=4;
            else if (!strcmp(v,"--class=medium")) r.weight=2;
            else if (!strcmp(v,"--class=light")) r.weight=1;
            else if (!strncmp(v,"--agent=",8)) agent=v+8;
            else if (!strncmp(v,"--lock=",7)) lock=v+7;
            else if (!strncmp(v,"--coalesce=",11) && v[11]) merge=v+11;
            else if (!strcmp(v,"--preempt")) r.preempt=1;
            else return usage();
        }
        if (++i >= argc) return usage();
    }
    if (policy && strcmp(policy,"adaptive")) {
        if (!strcmp(policy,"fixed:2")) r.policy=2;
        else if (!strcmp(policy,"fixed:3")) r.policy=3;
        else return usage();
    }
    char **cmd = argv+i;
    const char *tool = base(cmd[0]);
    char physical[PATH_MAX];
    if (!realpath(".",physical)) DIE("cwd");
    bool repo;
    Key cwd=hash(0,physical);
    r.agent=agent ? hash(0,agent) : cwd;
    r.profile=command_key(learning_scope(physical,&repo),cmd);
    if (!lock) lock=cache_path(cmd);
    if (lock) r.lock=location(lock);
    if (automatic || explain) {
        History h=history(r.profile,NULL);
        bool skip=bypass() || excluded(cmd);
        bool forced=lock || merge || r.preferred || r.preempt || r.weight;
        int action=skip ? DIRECT : forced ? MANAGE : disposition(h,time(NULL));
        if (explain) {
            const char *reason=skip ? "bypass or shell safety" : forced ? "lock or explicit option" :
                action==SAMPLE ? "new or due for resampling" :
                action==DIRECT ? "below thresholds" :
                h.cool ? "waiting for three light runs" : "measured resource use";
            printf("%s (%s)",action==SAMPLE?"observe":action==DIRECT?"pass":"manage",reason);
            if (h.key) printf("  peak %.1f MiB  CPU %.3f s",(double)h.rss/MIB,h.cpu);
            printf("  [128 MiB or 0.5 CPU s]  scope=%s\n",repo?"repository":"directory");
            return 0;
        }
        if (repo && action==SAMPLE) {
            int fd=claim_sample(r.profile);
            // Another worktree can finish its measurement between our first
            // read and acquiring the lock. Recheck before running anything.
            h=history(r.profile,NULL);
            action=disposition(h,time(NULL));
            if (fd==PARENT_SAMPLING) action=DIRECT;
            else if (fd>=0) {
                if (action==SAMPLE) {
                    int status=measure(r.profile,cmd);
                    close(fd);
                    return status;
                }
                close(fd);
            } else if (action==SAMPLE) {
                // No usable result in time. Queue conservatively rather than
                // letting every sibling run an unmeasured job simultaneously.
                action=MANAGE;
                r.weight=4;
            }
        }
        if (action==DIRECT) { execvp(cmd[0],cmd); DIE(cmd[0]); }
        if (action==SAMPLE) return measure(r.profile,cmd);
        if (!forced) r.rss=h.rss;
        if (!r.weight && h.rss>=512*MIB) r.weight=4;
    }
    if (!r.weight) r.weight = automatic ? 2 :
        (!strcmp(tool,"cargo") || !strcmp(tool,"next") ? 4 : !strcmp(tool,"pytest") ? 1 : 2);
    if (merge) {
        r.merge = hash(command_key(cwd,cmd),merge);
        r.merge ^= r.lock;
    }
    if (cache_path(cmd))
        snprintf(r.name,sizeof r.name,"%s %s",tool,cmd[1]);
    else snprintf(r.name,sizeof r.name,"%s",tool);
    for (char *s = r.name; *s; s++) if ((unsigned char)*s < 32) *s='?';
    return run(r,cmd,automatic);
}
