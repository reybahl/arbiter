// The daemon renders one frame. Only the client changes terminal state.
static const char *policy_name(int id) {
    return id==2 ? "fixed:2" : id==3 ? "fixed:3" : id<0 ? "mixed" : "adaptive";
}
static void meter_bar(FILE *f, double fraction, int length, const char *color) {
    if (fraction < 0) fraction = 0;
    if (fraction > 1) fraction = 1;
    int filled=(int)(fraction*length+.5);
    fputs(color,f);
    for (int i=0;i<length;i++) {
        if (i==filled && *color) fputs("\033[38;5;239m",f);
        fputs(i<filled ? "━" : "─",f);
    }
    if (*color) fputs("\033[0m",f);
}
static void snapshot(int fd, const Request *r) {
    double t=now();
    int active=0, waiting=0, policy=-2;
    EACH(j) if (j->state>=QUEUED) {
        if (j->state==RUNNING) active++; else waiting++;
        if (policy==-2) policy=j->req.policy;
        if (j->req.policy!=policy) policy=-1;
    }
    if (policy==-2) policy=last_policy;
    char *buf=NULL;
    size_t len=0;
    FILE *f=open_memstream(&buf,&len);
    if (!f) return;
    bool live=r->weight>0, color=live && r->group;
    const char *bold=color?"\033[1m":"", *muted=color?"\033[38;5;245m":"";
    const char *green=color?"\033[1;38;5;79m":"", *gold=color?"\033[38;5;215m":"";
    const char *off=color?"\033[0m":"";
    const char *level=host.pressure>=4?"critical":host.pressure>1?"warning":"normal";
    const char *tone=host.pressure>=4 && color?"\033[1;31m":host.pressure>1?gold:green;
    if (live) {
        int width=r->weight;
        if (width<58 || r->pid<11) {
            fprintf(f," arbiter   %d active   %d waiting\n CPU %.0f%%   pressure %s\n q quit",active,waiting,busy*100,level);
            goto send;
        }
        fprintf(f," %sarbiter%s  /  %-8s   %s%d active%s   %s%d waiting%s   %sq quit%s\n\n",
                green,off,policy_name(policy),bold,active,off,gold,waiting,off,muted,off);
        int length=width>83 ? 32 : width-50;
        fprintf(f," RAM   ");
        meter_bar(f,host.total ? 1.-(double)host.available/host.total : 0,length,tone);
        fprintf(f,"  %4.1f GiB avail.   %s%s%s\n SWAP  ",host.available/(1024.*MIB),tone,level,off);
        meter_bar(f,host.swap_total ? (double)host.swap/host.swap_total : 0,length,gold);
        fprintf(f,"  %4.1f GiB used     %.1f MiB/s out\n CPU   ",host.swap/(1024.*MIB),swap_rate);
        meter_bar(f,busy,length,green);
        fprintf(f,"  %3.0f%% busy         %d cores\n\n",busy*100,host.cores);
        if (width>=80)
            fprintf(f,"%s %-8s  %-15s %6s %13s  %5s %7s %7s%s\n",muted,"STATE","COMMAND","PID","RSS/PEAK MiB","PORT","WAIT","AGE",off);
        else fprintf(f,"%s %-8s %-11s %11s  %5s %7s%s\n",muted,"STATE","COMMAND","RSS/PEAK","PORT","WAIT",off);
        int lines=r->pid-12;
        if (!active && !waiting) fprintf(f,"%s no work in flight%s\n",muted,off);
        int left=active+waiting;
        for (int pass=0;pass<2;pass++) EACH(j) if (j->state>=QUEUED) {
            bool run=j->state==RUNNING;
            if (run!=(pass==0) || lines<=0) continue;
            lines--; left--;
            char rss[40], portstr[16], age[24];
            if (run) {
                snprintf(rss,sizeof rss,"%llu/%llu",j->live/MIB,j->predicted/MIB);
                snprintf(portstr,sizeof portstr,"%d",j->grant.port);
                snprintf(age,sizeof age,"%.1fs",t-j->began);
            } else {
                strcpy(rss,"-"); strcpy(portstr,"-"); strcpy(age,"-");
            }
            const char *state=j->resume?"paused":run?"running":j->state==FOLLOW?"joined":"queued";
            fprintf(f," %s%-8s%s",run && !j->resume?green:gold,state,off);
            if (width>=80)
                fprintf(f,"  %-15.15s %6d %13s  %5s %6.1fs %7s\n",j->req.name,j->req.pid,rss,portstr,
                        (run?j->began:t)-j->entered,age);
            else fprintf(f," %-11.11s %11s  %5s %6.1fs\n",j->req.name,rss,portstr,(run?j->began:t)-j->entered);
        }
        if (left) fprintf(f," + %d more\n",left);
        else fputc('\n',f);
        fprintf(f," %s%lu%s jobs run   %s%lu%s busy ports avoided   %d merged\n"
                  " %s%.2f GiB%s max RSS deferred %s(queued peak estimate)%s",
                  bold,started_jobs,off,bold,redirects,off,merges,bold,max_deferred/(1024.*MIB),off,muted,off);
    } else {
        fprintf(f,"arbiter  %s  CPU %.0f%%  budget %d/%d  RAM est. %llu MiB available  pressure %s  swap %llu MiB  out %.1f MiB/s  stops %d  merged %d\n",
                policy_name(policy),busy*100,budget,host.cores,host.available/MIB,level,host.swap/MIB,swap_rate,stops,merges);
        fprintf(f,"STATE      PID   PORT  CPU  PEAK   RSS  HELD    WAIT     RUN  AGENT     COMMAND\n");
        EACH(j) if (j->state>=QUEUED) {
            bool run=j->state==RUNNING;
            fprintf(f,"%-7s %6d  %5d   %2d %5llu %5llu %5d %6.2fs %6.2fs  %08x  %s\n",
                    j->resume?"paused":run?"running":j->state==FOLLOW?"joined":"queued",
                    j->req.pid,j->grant.port,j->grant.weight,j->predicted/MIB,j->live/MIB,
                    run?remaining(j,t):j->grant.ram,(run?j->began:t)-j->entered,
                    run?t-j->began:0,(unsigned)j->req.agent,j->req.name);
        }
        fprintf(f,"%lu jobs run   %lu busy ports avoided   %llu MiB max RSS deferred (queued peak estimate)\n",
                started_jobs,redirects,max_deferred/MIB);
    }
send:
    if (!fclose(f) && buf) {
        for (size_t off = 0; off < len; ) {
            ssize_t n = write(fd, buf + off, len - off);
            if (n <= 0) break;
            off += (size_t)n;
        }
    }
    free(buf);
}

static struct termios saved_terminal;
static volatile sig_atomic_t finished;
static void leave_top(int sig) { finished=sig; }
static void restore_terminal(void) {
    tcsetattr(STDIN_FILENO,TCSAFLUSH,&saved_terminal);
    fputs("\033[0m\033[?25h\033[?1049l",stdout);
    fflush(stdout);
}
static int dashboard(void) {
    struct termios mode;
    if (tcgetattr(STDIN_FILENO,&saved_terminal)) DIE("terminal");
    mode=saved_terminal;
    mode.c_lflag &= ~(ICANON|ECHO);
    mode.c_cc[VMIN]=1; mode.c_cc[VTIME]=0;
    signal(SIGINT,leave_top); signal(SIGTERM,leave_top); signal(SIGHUP,leave_top);
    signal(SIGQUIT,leave_top); signal(SIGTSTP,leave_top);
    if (tcsetattr(STDIN_FILENO,TCSANOW,&mode)) DIE("terminal");
    atexit(restore_terminal);
    fputs("\033[?1049h\033[?25l",stdout);
    while (!finished) {
        struct winsize w={0};
        ioctl(STDOUT_FILENO,TIOCGWINSZ,&w);
        int fd=connect_daemon();
        send_request(fd,(Request){.op=TOP,.weight=w.ws_col?w.ws_col:80,.pid=w.ws_row?w.ws_row:24,
                                  .group=getenv("NO_COLOR")==NULL});
        char buf[32768];
        ssize_t n=recv(fd,buf,sizeof buf,MSG_WAITALL);
        close(fd);
        if (n<=0) return 125;
        fputs("\033[H",stdout);
        for (ssize_t i=0;i<n;i++) {
            if (buf[i]=='\n') fputs("\033[K",stdout);
            putchar(buf[i]);
        }
        fputs("\033[J",stdout); fflush(stdout);
        struct pollfd input={.fd=STDIN_FILENO,.events=POLLIN};
        if (!finished && poll(&input,1,500)>0) {
            char key;
            if (read(0,&key,1)!=1 || key=='q' || key=='Q' || key==3) break;
        }
    }
    return 0;
}
