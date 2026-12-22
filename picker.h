// The installer gives this process the controlling terminal on stdin and
// stderr. Keep stdout exclusively for the selected names, even under curl | sh.
static const char *const agent_ids[]={"claude","codex","opencode"};
static const char *const agent_labels[]={"Claude Code","Codex","OpenCode"};
enum { PICK_CANCEL=-1, PICK_ERROR=-2 };
static volatile sig_atomic_t picker_signal;
static void stop_picker(int sig) { picker_signal=sig; }

static int menu_byte(void) {
    unsigned char c;
    return !picker_signal && read(0,&c,1)==1 ? c : -1;
}
static int menu_key(const struct termios *raw) {
    int c=menu_byte();
    if (c!=27) return c;
    // macOS /dev/tty may report readable even when an ESC has no suffix.
    struct termios timed=*raw;
    timed.c_cc[VMIN]=0; timed.c_cc[VTIME]=1;
    if (tcsetattr(0,TCSANOW,&timed)) return 27;
    c=menu_byte();
    if (c=='[' || c=='O') {
        do { c=menu_byte(); } while (c>=32 && c<64);
    } else c=c<0 ? 27 : 0;
    tcsetattr(0,TCSANOW,raw);
    if (c==27) return 27;
    return c=='A' ? 'k' : c=='B' ? 'j' : 0;
}

static int pick_agents(const char *exe) {
    struct termios saved;
    if (!isatty(2) || tcgetattr(0,&saved)) return PICK_ERROR;
    const char *hint[3];
    int mask=0, cursor=0;
    for (int i=0;i<3;i++) {
        Edit e={.agent=agent_ids[i]};
        bool ok=prepare_edit(&e,"status",exe);
        bool found=external_command(agent_ids[i]) || (*e.file && !access(e.file,F_OK));
        hint[i]=!ok?"check config":e.installed?"already configured":found?"detected":"not detected";
        if (ok && (e.installed || found)) mask|=1<<i;
        free(e.old); free(e.replacement);
    }
    bool color=!getenv("NO_COLOR") && (!getenv("TERM") || strcmp(getenv("TERM"),"dumb"));
    const char *accent=color?"\033[1;38;5;79m":"", *dim=color?"\033[38;5;245m":"";
    const char *bold=color?"\033[1m":"", *off=color?"\033[0m":"";
    struct winsize w={0};
    ioctl(2,TIOCGWINSZ,&w);
    bool small=w.ws_col && w.ws_col<70;
    struct termios raw=saved;
    raw.c_lflag &= ~(ECHO|ICANON);
    raw.c_cc[VMIN]=1; raw.c_cc[VTIME]=0;
    struct sigaction sa={.sa_handler=stop_picker}, old[5];
    int signals[]={SIGINT,SIGTERM,SIGHUP,SIGQUIT,SIGTSTP};
    sigemptyset(&sa.sa_mask);
    for (int i=0;i<5;i++) sigaction(signals[i],&sa,&old[i]);
    int result=PICK_ERROR;
    if (tcsetattr(0,TCSANOW,&raw)) goto restore;
    fprintf(stderr,"\033[?25l\n %s┌  arbiter%s\n %s│%s\n %s◆  Which agents should use arbiter?%s\n",
            accent,off,dim,off,bold,off);
    bool first=true;
    while (!picker_signal) {
        if (!first) fputs("\033[4A\r",stderr);
        first=false;
        for (int i=0;i<3;i++) {
            bool on=(mask & (1<<i))!=0;
            fprintf(stderr,"\033[2K %s│%s  %s%s %s %-12s%s",dim,off,
                    i==cursor?accent:on?bold:off,i==cursor?"❯":" ",on?"◼":"◻",agent_labels[i],off);
            if (!small) fprintf(stderr,"  %s%s%s",dim,hint[i],off);
            fputs("\n",stderr);
        }
        fprintf(stderr,"\033[2K %s│%s  %s%s%s\n\033[2K %s└  %s%s",dim,off,accent,
                mask==0?"Binary only":mask==7?"3 selected":(mask&(mask-1))?"2 selected":"1 selected",off,
                dim,small?"↑↓ move  space  enter  esc":"↑↓ move   space toggle   a all/none   enter confirm   esc cancel",off);
        fflush(stderr);
        int key=menu_key(&raw);
        if (key<0 || key==27 || key==3 || key==4 || key=='q' || key=='Q') {
            result=PICK_CANCEL; break;
        }
        if (key=='\r' || key=='\n') { result=mask; break; }
        if (key=='k') cursor=(cursor+2)%3;
        if (key=='j' || key=='\t') cursor=(cursor+1)%3;
        if (key==' ') mask^=1<<cursor;
        if (key=='a' || key=='A') mask=mask==7 ? 0 : 7;
    }
    if (picker_signal) result=PICK_CANCEL;
    fprintf(stderr,"\r\033[4A\033[J %s└%s  %s",accent,off,
            result<0?"Cancelled. Nothing changed.":!result?"Install binary only":"Set up");
    for (int i=0;i<3 && result>0;i++) if (result&(1<<i))
        fprintf(stderr,"%s%s",result&((1<<i)-1)?", ":" ",agent_labels[i]);
    fputs("\033[?25h\n\n",stderr);
    fflush(stderr);
    tcsetattr(0,TCSAFLUSH,&saved);
restore:
    for (int i=0;i<5;i++) sigaction(signals[i],&old[i],NULL);
    return result;
}
