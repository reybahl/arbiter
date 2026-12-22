// Admission history is separate from the daemon's sizing profiles. Observing
// a cold command needs neither a daemon nor changes to its execution environment.
enum { SAMPLE, DIRECT, MANAGE };
enum { CHEAP_TTL=900, DEMOTE_AFTER=3 };
typedef struct {
    Key key;
    uint64_t rss;
    double cpu;
    long long at;
    int cool;
} History;

static bool expensive(uint64_t rss, double cpu) {
    return rss >= 128*MIB || cpu >= .5;
}
static Key command_key(Key cwd, char **cmd) {
    for (int i=0;cmd[i];i++) cwd=hash(cwd,cmd[i]);
    return cwd;
}
static int disposition(History h, long long t) {
    if (!h.key) return SAMPLE;
    if (h.cool<DEMOTE_AFTER) return MANAGE;
    if (h.at>t || t-h.at>=CHEAP_TTL) return SAMPLE;
    return DIRECT;
}
static History history(Key key, const Request *measurement) {
    History result={0};
    const char *custom=getenv("ARBITER_HOME"), *home=getenv("HOME");
    const char *dir=custom ? custom : home;
    if (!dir || dir[0]!='/') return result;
    char file[PATH_MAX],tmp[PATH_MAX],lockpath[PATH_MAX];
    if (snprintf(file,sizeof file,"%s%s/auto.tsv",dir,custom?"":"/.local/run") >= (int)sizeof file-16)
        return result;

    // Readers use an atomic snapshot. Serialize only the short completion
    // update so simultaneous samples cannot overwrite one another.
    int lock=-1;
    if (measurement) {
        snprintf(lockpath,sizeof lockpath,"%s.lock",file);
        lock=open(lockpath,O_CREAT|O_RDWR|O_NOFOLLOW,0600);
        if (lock<0) return result;
        if (flock(lock,LOCK_EX)) { close(lock); return result; }
    }
    History rows[MAX_PROFILES];
    size_t n=0;
    FILE *f=fopen(file,"r");
    if (f) {
        History h;
        while (n<MAX_PROFILES && fscanf(f,"%llx%llu%lf%lld%d",&h.key,&h.rss,&h.cpu,&h.at,&h.cool)==5) {
            if (h.key==key) { result=h; if (!measurement) break; }
            else rows[n++]=h;
        }
        fclose(f);
    }
    if (!measurement) return result;
    int cool=0;
    if (!expensive(measurement->rss,measurement->cpu))
        cool=result.key && result.cool<DEMOTE_AFTER ? result.cool+1 : DEMOTE_AFTER;
    result=(History){key,measurement->rss,measurement->cpu,time(NULL),cool};
    snprintf(tmp,sizeof tmp,"%s.XXXXXX",file);
    int fd=mkstemp(tmp);
    if (fd>=0) {
        FILE *out=fdopen(fd,"w");
        if (out) {
            for (size_t i=0;i<=n && i<MAX_PROFILES;i++) {
                History row=i ? rows[i-1] : result;
                if (fprintf(out,"%016llx\t%llu\t%.6f\t%lld\t%d\n",row.key,row.rss,row.cpu,row.at,row.cool)<0)
                    break;
            }
            bool ok=!ferror(out);
            if (!fclose(out) && ok && !rename(tmp,file)) tmp[0]=0;
        } else close(fd);
        if (*tmp) unlink(tmp);
    }
    close(lock);
    return result;
}
static bool bypass(void) {
    return getenv("ARBITER_ACTIVE") || getenv("ARBITER_BYPASS");
}
// These are shared-directory protections, independent of the CPU/RSS policy.
static const char *cache_path(char **cmd) {
    const char *tool=base(cmd[0]), *verb=cmd[1];
    if (!verb) return NULL;
    if (!strcmp(tool,"cargo") &&
        (!strcmp(verb,"build") || !strcmp(verb,"check") || !strcmp(verb,"test"))) {
        const char *dir=getenv("CARGO_TARGET_DIR");
        return dir ? dir : "target";
    }
    if (!strcmp(tool,"npm") || !strcmp(tool,"pnpm") || !strcmp(tool,"bun")) {
        if (!strcmp(verb,"install") || !strcmp(verb,"ci") ||
            !strcmp(verb,"add") || !strcmp(verb,"i")) return "node_modules";
    }
    return NULL;
}

static Request collect(pid_t pid, double start) {
    int status;
    struct rusage u;
    while (wait4(pid,&status,0,&u)<0) if (errno!=EINTR) DIE("wait4");
    target=0;
    return (Request){.op=DONE,.wall=now()-start,.cpu=secs(u.ru_utime)+secs(u.ru_stime),
                     .rss=u.ru_maxrss,.status=WIFEXITED(status)?WEXITSTATUS(status):128+WTERMSIG(status)};
}
static int measure(Key key,char **cmd) {
    double start=now();
    pid_t p=fork();
    if (p<=0) {
        // If the observer cannot fork, still run the command.
        execvp(cmd[0],cmd);
        perror(cmd[0]); _exit(127);
    }
    target=p;
    signal(SIGINT,forward); signal(SIGTERM,forward); signal(SIGHUP,forward);
    Request done=collect(p,start);
    // Failed builds and tests can also be expensive. Do not demote a
    // known-heavy job on a failed or interrupted run.
    if (!done.status || expensive(done.rss,done.cpu)) history(key,&done);
    return done.status;
}
