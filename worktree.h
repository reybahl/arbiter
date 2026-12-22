// Resolve Git's on-disk worktree pointers locally. Do not launch Git, load
// repository config or follow non-regular files as metadata.
static bool join_path(char out[PATH_MAX], const char *dir, const char *name) {
    return snprintf(out,PATH_MAX,"%s%s%s",dir,!strcmp(dir,"/")?"":"/",name)<PATH_MAX;
}

static bool git_pointer(const char *file, const char *prefix, const char *dir,
                        char resolved[PATH_MAX]) {
    int fd=open(file,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    if (fd<0) return false;
    char line[PATH_MAX+16], pathbuf[PATH_MAX];
    struct stat st;
    ssize_t n=-1;
    if (!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size>0 &&
        st.st_size<(off_t)sizeof line) n=read(fd,line,sizeof line-1);
    close(fd);
    if (n<=0 || n!=st.st_size || memchr(line,0,(size_t)n)) return false;
    while (n && (line[n-1]=='\n' || line[n-1]=='\r')) n--;
    line[n]=0;
    size_t len=strlen(prefix);
    if ((size_t)n<=len || strncmp(line,prefix,len) || strchr(line,'\n')) return false;
    const char *target=line+len;
    if (*target!='/') {
        if (!join_path(pathbuf,dir,target)) return false;
        target=pathbuf;
    }
    return realpath(target,resolved)!=NULL;
}

// Only learning uses this identity. Leases, fairness, locks and coalescing
// continue to use the physical checkout. Stop at the closest repository.
static Key learning_scope(const char *cwd, bool *repo) {
    char dir[PATH_MAX], file[PATH_MAX], git[PATH_MAX], common[PATH_MAX];
    struct stat st;
    Key local=hash(0,cwd);
    if (repo) *repo=false;
    if (strlcpy(dir,cwd,sizeof dir)>=sizeof dir) return local;
    for (;;) {
        if (!join_path(file,dir,".git")) return local;
        if (!lstat(file,&st)) break;
        if (errno!=ENOENT || !strcmp(dir,"/")) return local;
        char *slash=strrchr(dir,'/');
        if (!slash) return local;
        slash[slash==dir ? 1 : 0]=0;
    }
    if (S_ISDIR(st.st_mode)) {
        if (!realpath(file,git)) return local;
    } else if (!S_ISREG(st.st_mode) || !git_pointer(file,"gitdir: ",dir,git)) {
        return local;
    }
    if (!join_path(file,git,"commondir")) return local;
    if (!lstat(file,&st)) {
        if (!S_ISREG(st.st_mode) || !git_pointer(file,"",git,common)) return local;
    } else {
        if (errno!=ENOENT) return local;
        strcpy(common,git);
    }
    if (!join_path(file,git,"HEAD") || stat(file,&st) || !S_ISREG(st.st_mode) ||
        !join_path(file,common,"objects") || stat(file,&st) || !S_ISDIR(st.st_mode))
        return local;
    const char *rel=cwd+strlen(dir);
    if (*rel=='/') rel++;
    if (repo) *repo=true;
    // Encode a normal common dir as the equivalent path in the main tree.
    // This preserves v0.2.0 main-checkout hashes even for a branch-only path.
    // Never realpath the synthesized path: the main checkout may lack it.
    char *tail=strrchr(common,'/');
    if (tail && !strcmp(tail,"/.git")) {
        tail[tail==common ? 1 : 0]=0;
        if (!*rel) return hash(0,common);
        if (join_path(file,common,rel)) return hash(0,file);
    }
    // Bare repositories, separate git dirs and submodules have no reliably
    // derivable main working tree. Domain-separate those keys from cwd keys.
    return hash(hash(hash(0,"git-common"),common),rel);
}

// One byte-range lock per profile in a single empty file. Locks die with
// the observer, including on SIGKILL. Neither a lockfile per argv nor polling
// is needed. Never wait indefinitely on a long-running first invocation.
enum { SAMPLE_PENDING=-1, PARENT_SAMPLING=-2 };
static int claim_sample(Key key) {
    char file[PATH_MAX];
    if (!join_path(file,root,"samples.lock")) return SAMPLE_PENDING;
    int fd=open(file,O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW,0600);
    if (fd<0) return SAMPLE_PENDING;
    struct flock range={.l_type=F_WRLCK,.l_whence=SEEK_SET,
                        .l_start=(off_t)(key & 0x3fffffffffffffffULL),.l_len=1};
    if (!fcntl(fd,F_SETLK,&range)) return fd;
    if ((errno==EAGAIN || errno==EACCES) && !fcntl(fd,F_GETLK,&range) &&
        range.l_type!=F_UNLCK && range.l_pid>1) {
        // A PATH shim can be invoked inside the observing hook wrapper.
        if (range.l_pid==getppid()) { close(fd); return PARENT_SAMPLING; }
        int q=kqueue();
        if (q>=0) {
            struct kevent note,event;
            EV_SET(&note,range.l_pid,EVFILT_PROC,EV_ADD|EV_ONESHOT,NOTE_EXIT,0,NULL);
            struct timespec limit={.tv_sec=10};
            (void)kevent(q,&note,1,&event,1,&limit);
            close(q);
        }
    }
    close(fd);
    return SAMPLE_PENDING;
}
