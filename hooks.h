// Optional integrations. No shell evaluation, token expansion or command execution.
#include <ctype.h>
#include <stdarg.h>

static char *format(const char *fmt, ...) {
    char *s = NULL;
    va_list ap;
    va_start(ap,fmt);
    int n=vasprintf(&s,fmt,ap);
    va_end(ap);
    if (n<0) DIE("format");
    return s;
}
static char *quoted(const char *s, char quote) {
    char *out=malloc(strlen(s)*4+3);
    if (!out) DIE("quote");
    char *p=out;
    *p++=quote;
    for (; *s; s++) {
        if ((unsigned char)*s<32) { fprintf(stderr,"unsupported control character\n"); exit(2); }
        if (quote=='\'' && *s=='\'') { memcpy(p,"'\\''",4); p+=4; continue; }
        if (quote=='"' && (*s=='"' || *s=='\\')) *p++='\\';
        *p++=*s;
    }
    *p++=quote; *p=0;
    return out;
}
static bool interactive_flag(const char *arg) {
    const char *flags[]={"-w","--watch","--watchAll","-i","--interactive","--pdb",
                         "--trace","--help","-h","--version","-V","--init",NULL};
    for (int i=0; flags[i]; i++) {
        size_t n=strlen(flags[i]);
        if (!strncmp(arg,flags[i],n) && (!arg[n] || arg[n]=='=')) return true;
    }
    return false;
}
// A hook cannot exec a shell-only function, alias or builtin. If we cannot
// find an external executable, leave resolution entirely to the user's shell.
static bool executable_file(const char *file) {
    struct stat st;
    return !access(file, X_OK) && !stat(file, &st) && S_ISREG(st.st_mode);
}
static bool external_command(const char *name) {
    if (strchr(name,'/')) return executable_file(name);
    const char *paths=getenv("PATH");
    if (!paths) return false;
    const char *part=paths;
    for (;;) {
        size_t len=strcspn(part,":");
        char file[PATH_MAX];
        if (len<sizeof file && snprintf(file,sizeof file,"%.*s/%s",
            len ? (int)len : 1,len ? part : ".",name)<(int)sizeof file && executable_file(file))
            return true;
        if (!part[len]) return false;
        part+=len+1;
    }
}
// Protect interactive programs and shell builtins with external namesakes.
// These exclusions never decide what is expensive.
static bool excluded(char **cmd) {
    static const char *const shell[]={
        "arbiter","sh","bash","dash","zsh","fish","ksh","csh","tcsh","nu",
        "sudo","su","ssh","login","env","xargs","exec","command","builtin",
        "alias","unalias","cd","pwd","set","unset","source",".",":","export",
        "eval","exit","jobs","wait","fg","bg","kill","type","which","umask",
        "read","trap","echo","printf","time","ulimit","test","true","false",
        "vi","vim","nvim","less","more","nano","top","htop","tmux","screen",
        "claude","codex","opencode",NULL
    };
    const char *tool=base(cmd[0]);
    for (int i=0;shell[i];i++) if (!strcmp(tool,shell[i])) return true;
    // Interactive and long-lived subcommands must not hold a slot indefinitely.
    if (cmd[1] && (!strcmp(cmd[1],"dev") || !strcmp(cmd[1],"login") ||
        !strcmp(cmd[1],"repl") || !strcmp(cmd[1],"shell") || !strcmp(cmd[1],"watch")))
        return true;
    if (!cmd[1] && (!strncmp(tool,"python",6) || !strcmp(tool,"node") ||
        !strcmp(tool,"ruby") || !strcmp(tool,"irb") || !strcmp(tool,"sqlite3"))) return true;
    for (int i=1;cmd[i];i++) if (interactive_flag(cmd[i])) return true;
    return false;
}
// Tokenize only to look up history. The shell receives the original text.
// Ambiguous syntax, including substitutions, is never interpreted here.
static bool simple_command(const char *s) {
    if (bypass() || strlen(s)>8192) return false;
    char storage[8193],*p=storage,*args[129];
    int n=0;
    while (*s) {
        while (*s==' ') s++;
        if (!*s) break;
        if (n==128) return false;
        args[n++]=p;
        char q=0;
        while (*s && (q || *s!=' ')) {
            char c=*s++;
            if ((unsigned char)c<32 || c=='\\' || c==96 || c=='$') return false;
            if (q) {
                if (c==q) q=0;
                else *p++=c;
                continue;
            }
            if (c=='\'' || c=='"') { q=c; continue; }
            if (strchr(";&|<>(){}#!*?[]~",c)) return false;
            *p++=c;
        }
        if (q) return false;
        *p++=0;
    }
    args[n]=NULL;
    if (!n || !args[0][0] || args[0][0]=='-' || strchr(args[0],'=') ||
        excluded(args) || !external_command(args[0])) return false;
    if (cache_path(args)) return true;
    char cwd[PATH_MAX];
    if (!realpath(".",cwd)) return false;
    History h=history(command_key(learning_scope(cwd,NULL),args),NULL);
    return disposition(h,time(NULL))!=DIRECT;
}

// A bounded JSON reader. Keep original spans so even fields we don't know
// about (including numeric values, quotes and indentation) survive editing.
typedef struct { const char *start, *end; int next; } Span;
typedef struct { const char *p; Span *nodes; int used; bool invalid; } Document;
enum { JSON_LIMIT=32768, INPUT_LIMIT=1024*1024 };
static void blanks(Document *d) { d->p+=strspn(d->p," \r\t\n"); }
static bool take(Document *d, char c) {
    if (*d->p!=c) return false;
    d->p++; return true;
}
static bool number_part(Document *d) {
    const char *s=d->p;
    d->p+=strspn(d->p,"0123456789");
    return s!=d->p;
}
static bool value(Document *d, int depth) {
    if (depth>64 || d->used>=JSON_LIMIT) return false;
    blanks(d);
    Span *v=&d->nodes[d->used++];
    v->start=d->p;
    if (take(d,'{') || take(d,'[')) {
        bool object=*v->start=='{';
        char close=object?'}':']';
        blanks(d);
        if (!take(d,close)) {
            do {
                blanks(d);
                if (object) {
                    if (*d->p!='"' || !value(d,depth+1)) return false;
                    blanks(d);
                    if (!take(d,':')) return false;
                }
                if (!value(d,depth+1)) return false;
                blanks(d);
            } while (take(d,','));
            if (!take(d,close)) return false;
        }
    } else if (take(d,'"')) {
        while (!take(d,'"')) {
            if ((unsigned char)*d->p<32) return false;
            if (take(d,'\\')) {
                if (take(d,'u')) {
                    for (int i=0;i<4;i++) {
                        if (!isxdigit((unsigned char)*d->p)) return false;
                        d->p++;
                    }
                    continue;
                }
                if (!*d->p || !strchr("\"\\/bfnrt",*d->p)) return false;
            }
            d->p++;
        }
    } else if (!strncmp(d->p,"null",4) || !strncmp(d->p,"true",4)) d->p+=4;
    else if (!strncmp(d->p,"false",5)) d->p+=5;
    else {
        take(d,'-');
        if (!take(d,'0') && !number_part(d)) return false;
        if (take(d,'.') && !number_part(d)) return false;
        if (take(d,'e') || take(d,'E')) {
            if (!take(d,'-')) take(d,'+');
            if (!number_part(d)) return false;
        }
    }
    v->end=d->p; v->next=d->used;
    return true;
}
static int parse(Document *d, const char *s) {
    *d=(Document){.p=s,.nodes=calloc(JSON_LIMIT,sizeof(Span)),.used=1};
    if (!d->nodes) DIE("json");
    if (!value(d,0)) return 0;
    blanks(d);
    return !*d->p && *d->nodes[1].start=='{';
}
static bool equal(Span s, const char *word) {
    return s.start && *s.start=='"' && (size_t)(s.end-s.start)==strlen(word)+2 &&
           !memcmp(s.start+1,word,strlen(word));
}
static int member(Document *d,int obj,const char *name) {
    if (!obj) return 0;
    Span *v=d->nodes;
    if (*v[obj].start!='{') { d->invalid=true; return 0; }
    int found=0;
    for (int k=obj+1;k<v[obj].next;k=v[k+1].next) {
        if (memchr(v[k].start,'\\',(size_t)(v[k].end-v[k].start))) d->invalid=true;
        if (equal(v[k],name)) {
            if (found) d->invalid=true;
            found=k+1;
        }
    }
    return found;
}
static char *read_text(FILE *f) {
    char *s=malloc(INPUT_LIMIT+1);
    if (!s) DIE("read");
    size_t n=fread(s,1,INPUT_LIMIT,f);
    if (n==INPUT_LIMIT || ferror(f) || memchr(s,0,n)) { free(s); return NULL; }
    s[n]=0; return s;
}
static void chdir_span(Span s) {
    if (!s.start || *s.start!='"' || s.end-s.start<2) return;
    char *dir=strndup(s.start+1,(size_t)(s.end-s.start-2));
    if (!dir) DIE("cwd");
    char *dst=dir;
    for (char *p=dir; *p; p++) {
        if (*p=='\\' && (p[1]=='"' || p[1]=='/' || p[1]=='\\')) p++;
        *dst++=*p;
    }
    *dst=0;
    if (*dir=='/') (void)chdir(dir);
    free(dir);
}
static char *decode_command(Span c) {
    // Decode only escaped quote/slash. Skip Unicode escapes, control
    // characters and backslashes rather than guessing shell semantics.
    char *plain=strndup(c.start+1,(size_t)(c.end-c.start-2));
    if (!plain) DIE("command");
    char *dst=plain;
    for (char *p=plain; *p; p++) {
        if (*p=='\\' && (p[1]=='"' || p[1]=='/')) p++;
        *dst++=*p;
    }
    *dst=0;
    return plain;
}
static int hook_payload(const char *agent, const char *exe) {
    char *s=read_text(stdin);
    if (!s) return 0;
    char *bin=quoted(exe,'\'');
    if (!strcmp(agent,"rewrite")) {
        if (simple_command(s)) printf("%s run --auto -- %s",bin,s);
    } else if (!strcmp(agent,"antigravity")) {
        Document d;
        int obj=parse(&d,s);
        int ev=member(&d,obj,"hookEventName");
        int tc=member(&d,obj,"toolCall");
        int name=member(&d,tc,"name");
        int args=member(&d,tc,"args");
        int cmd=member(&d,args,"CommandLine");
        int cwd=member(&d,obj,"cwd");
        Span c=d.nodes[cmd];
        bool rewrote=false;
        if (!d.invalid && equal(d.nodes[ev],"PreToolUse") &&
            equal(d.nodes[name],"run_command") && cmd && *c.start=='"') {
            if (cwd) chdir_span(d.nodes[cwd]);
            char *plain=decode_command(c);
            if (simple_command(plain)) {
                char *prefix=format("%s run --auto -- ",bin);
                char *encoded=quoted(prefix,'"');
                printf("{\"decision\":\"allow\",\"overwrite\":{\"CommandLine\":\"");
                fwrite(encoded+1,1,strlen(encoded)-2,stdout);
                fwrite(c.start+1,1,(size_t)(c.end-c.start-1),stdout);
                puts("}}");
                free(prefix); free(encoded);
                rewrote=true;
            }
            free(plain);
        }
        if (!rewrote) puts("{}");
        free(d.nodes);
    } else if (!strcmp(agent,"cursor")) {
        Document d;
        int obj=parse(&d,s);
        int tool=member(&d,obj,"tool_name");
        int ev=member(&d,obj,"hook_event_name");
        int input=member(&d,obj,"tool_input");
        int cmd=member(&d,input,"command");
        int cwd=member(&d,obj,"cwd");
        if (!cwd) cwd=member(&d,input,"cwd");
        if (!cwd || (d.nodes[cwd].end-d.nodes[cwd].start)<=2) {
            int roots=member(&d,obj,"workspace_roots");
            if (roots && *d.nodes[roots].start=='[' && roots+1<d.nodes[roots].next) cwd=roots+1;
        }
        Span in=d.nodes[input], c=d.nodes[cmd];
        bool rewrote=false;
        if (!d.invalid && (equal(d.nodes[tool],"Shell") || equal(d.nodes[tool],"Bash") ||
            equal(d.nodes[tool],"run_terminal_command")) &&
            (!ev || equal(d.nodes[ev],"preToolUse") || equal(d.nodes[ev],"PreToolUse")) &&
            cmd && *c.start=='"') {
            if (cwd) chdir_span(d.nodes[cwd]);
            char *plain=decode_command(c);
            if (simple_command(plain)) {
                char *prefix=format("%s run --auto -- ",bin);
                char *encoded=quoted(prefix,'"');
                printf("{\"updated_input\":");
                fwrite(in.start,1,(size_t)(c.start-in.start+1),stdout);
                fwrite(encoded+1,1,strlen(encoded)-2,stdout);
                fwrite(c.start+1,1,(size_t)(in.end-c.start-1),stdout);
                puts("}");
                free(prefix); free(encoded);
                rewrote=true;
            }
            free(plain);
        }
        if (!rewrote) puts("{}");
        free(d.nodes);
    } else {
        Document d;
        int obj=parse(&d,s);
        int tool=member(&d,obj,"tool_name");
        int ev=member(&d,obj,"hook_event_name");
        int input=member(&d,obj,"tool_input");
        int cmd=member(&d,input,"command");
        int cwd=member(&d,obj,"cwd");
        Span in=d.nodes[input], c=d.nodes[cmd];
        if (!d.invalid && (equal(d.nodes[tool],"Bash") || equal(d.nodes[tool],"run_terminal_command")) &&
            equal(d.nodes[ev],"PreToolUse") && cmd && *c.start=='"') {
            if (cwd) chdir_span(d.nodes[cwd]);
            char *plain=decode_command(c);
            if (simple_command(plain)) {
                char *prefix=format("%s run --auto -- ",bin);
                char *encoded=quoted(prefix,'"');
                printf("{\"hookSpecificOutput\":{\"hookEventName\":\"PreToolUse\",%s\"updatedInput\":",
                       !strcmp(agent,"codex")?"\"permissionDecision\":\"allow\",":"");
                fwrite(in.start,1,(size_t)(c.start-in.start+1),stdout);
                fwrite(encoded+1,1,strlen(encoded)-2,stdout);
                fwrite(c.start+1,1,(size_t)(in.end-c.start-1),stdout);
                puts("}}");
                free(prefix); free(encoded);
            }
            free(plain);
        }
        free(d.nodes);
    }
    free(bin); free(s);
    return 0;
}

typedef struct {
    const char *agent;
    char file[PATH_MAX];
    char *old, *replacement;
    bool installed, change;
} Edit;
static char *plugin(const char *exe) {
    char *q=quoted(exe,'"');
    char *js=format(
        "// Managed by arbiter hook install.\n"
        "import { spawnSync } from 'node:child_process'\n"
        "function rewrite(tool, args) {\n"
        "  if (!['bash','shell'].includes(tool) || typeof args?.command !== 'string') return\n"
        "  if (process.env.ARBITER_BYPASS || process.env.ARBITER_ACTIVE) return\n"
        "  const p = spawnSync(%s, ['hook','rewrite'], {input: args.command, encoding: 'utf8', timeout: 1500})\n"
        "  if (p.status === 0 && p.stdout) args.command = p.stdout\n"
        "}\n"
        "export default {\n"
        "  id: 'arbiter',\n"
        "  async setup(ctx) {\n"
        "    await ctx.tool.hook('execute.before', event => rewrite(event.tool, event.input))\n"
        "  },\n"
        "  async server() {\n"
        "    return {'tool.execute.before': async (input, output) => rewrite(input.tool, output.args)}\n"
        "  }\n"
        "}\n",q);
    free(q); return js;
}
static char *splice(const char *s,const char *a,const char *b,const char *insert) {
    return format("%.*s%s%s",(int)(a-s),s,insert,b);
}
// Record which containers we created in the managed command. Never drop
// sibling entries or remove a container that has since acquired new contents.
static char *remove_entry(const char *s, Span *v, int parent, int item) {
    bool field=*v[parent].start=='{';
    int first=parent+1;
    const char *a=v[item-(field?1:0)].start;
    const char *b=v[item].end;
    if (a!=v[first].start) {
        while (a>s && isspace((unsigned char)a[-1])) a--;
        a--;
    } else if (v[item].next<v[parent].next) {
        b+=strspn(b," \n\r\t")+1;
    }
    return splice(s,a,b,"");
}
static bool json_config(Edit *e, const char *action, const char *exe) {
    const char *s=e->old?e->old:"{}";
    Document d;
    int root_obj=parse(&d,s);
    Span *v=d.nodes;
    int hooks=member(&d,root_obj,"hooks");
    int event=member(&d,hooks,"PreToolUse");
    int scope=!e->old ? 0 : !hooks ? 1 : !event ? 2 : 3;
    int entry=0;
    char *q=quoted(exe,'\'');
    if (!root_obj || (event && *v[event].start!='[')) d.invalid=true;
    for (int i=event+1; event && !d.invalid && i<v[event].next; i=v[i].next) {
        int arr=member(&d,i,"hooks");
        if (!arr || *v[arr].start!='[') { d.invalid=true; break; }
        for (int k=arr+1; k<v[arr].next; k=v[k].next) {
            int cmd=member(&d,k,"command");
            if (!cmd) continue;
            size_t len=(size_t)(v[cmd].end-v[cmd].start);
            if (!memmem(v[cmd].start,len," --arbiter-owned=",17)) continue;
            if (*v[cmd].start!='"' || entry || k!=arr+1 || v[k].next!=v[arr].next ||
                !equal(v[member(&d,i,"matcher")],"Bash") ||
                !equal(v[member(&d,k,"type")],"command")) d.invalid=true;
            int code=v[cmd].end[-2]-'0';
            char *expected=format("%s hook %s --arbiter-owned=%d",q,e->agent,code);
            char *encoded=quoted(expected,'"');
            if (code<0 || code>3 || strlen(encoded)!=len || memcmp(v[cmd].start,encoded,len)) d.invalid=true;
            free(expected); free(encoded);
            entry=i; scope=code;
        }
    }
    e->installed=entry!=0;
    if (!d.invalid && !entry && !strcmp(action,"install")) {
        char *cmd=format("%s hook %s --arbiter-owned=%d",q,e->agent,scope);
        char *encoded=quoted(cmd,'"');
        char *item=format("{\"matcher\":\"Bash\",\"hooks\":[{\"type\":\"command\",\"command\":%s}]}",encoded);
        int parent=event ? event : hooks ? hooks : root_obj;
        char *add=format("%s%s%s%s%s%s",hooks?"":"\"hooks\":{",event?"":"\"PreToolUse\":[",
                         item,event?"":"]",hooks?"":"}",v[parent].next>parent+1?",":"");
        const char *at=v[parent].start+1;
        e->replacement=splice(s,at,at,add); e->change=true;
        free(add); free(item); free(encoded); free(cmd);
    } else if (!d.invalid && entry && !strcmp(action,"uninstall")) {
        e->change=true;
        if (scope>=3 || entry!=event+1 || v[entry].next!=v[event].next)
            e->replacement=remove_entry(s,v,event,entry);
        else if (scope>=2 || event!=hooks+2 || v[event].next!=v[hooks].next)
            e->replacement=remove_entry(s,v,hooks,event);
        else if (scope>=1 || hooks!=root_obj+2 || v[hooks].next!=v[root_obj].next)
            e->replacement=remove_entry(s,v,root_obj,hooks);
    }
    free(d.nodes); free(q);
    return !d.invalid;
}
static bool cursor_config(Edit *e, const char *action, const char *exe) {
    const char *s=e->old?e->old:"{\"version\":1}";
    Document d;
    int root_obj=parse(&d,s);
    Span *v=d.nodes;
    int ver=member(&d,root_obj,"version");
    int hooks=member(&d,root_obj,"hooks");
    int event=member(&d,hooks,"preToolUse");
    int scope=!e->old ? 0 : !hooks ? 1 : !event ? 2 : 3;
    int entry=0;
    char *q=quoted(exe,'\'');
    if (!root_obj || (event && *v[event].start!='[')) d.invalid=true;
    for (int i=event+1; event && !d.invalid && i<v[event].next; i=v[i].next) {
        int cmd=member(&d,i,"command");
        if (!cmd) continue;
        size_t len=(size_t)(v[cmd].end-v[cmd].start);
        if (!memmem(v[cmd].start,len," --arbiter-owned=",17)) continue;
        int tp=member(&d,i,"type");
        if (*v[cmd].start!='"' || entry || !equal(v[member(&d,i,"matcher")],"Shell") ||
            (tp && !equal(v[tp],"command"))) d.invalid=true;
        int code=v[cmd].end[-2]-'0';
        char *expected=format("%s hook cursor --arbiter-owned=%d",q,code);
        char *encoded=quoted(expected,'"');
        if (code<0 || code>3 || strlen(encoded)!=len || memcmp(v[cmd].start,encoded,len)) d.invalid=true;
        free(expected); free(encoded);
        entry=i; scope=code;
    }
    e->installed=entry!=0;
    if (!d.invalid && !entry && !strcmp(action,"install")) {
        char *cmd=format("%s hook cursor --arbiter-owned=%d",q,scope);
        char *encoded=quoted(cmd,'"');
        char *item=format("{\"matcher\":\"Shell\",\"type\":\"command\",\"command\":%s}",encoded);
        int parent=event ? event : hooks ? hooks : root_obj;
        char *add=format("%s%s%s%s%s%s",hooks?"":"\"hooks\":{",event?"":"\"preToolUse\":[",
                         item,event?"":"]",hooks?"":"}",v[parent].next>parent+1?",":"");
        const char *at=v[parent].start+1;
        e->replacement=splice(s,at,at,add); e->change=true;
        free(add); free(item); free(encoded); free(cmd);
    } else if (!d.invalid && entry && !strcmp(action,"uninstall")) {
        e->change=true;
        int root_keys=0;
        for (int k=root_obj+1; k<v[root_obj].next; k=v[k+1].next) root_keys++;
        if (scope>=3 || entry!=event+1 || v[entry].next!=v[event].next)
            e->replacement=remove_entry(s,v,event,entry);
        else if (scope>=2 || event!=hooks+2 || v[event].next!=v[hooks].next)
            e->replacement=remove_entry(s,v,hooks,event);
        else if (scope>=1 || !(ver && root_keys==2))
            e->replacement=remove_entry(s,v,root_obj,hooks);
    }
    free(d.nodes); free(q);
    return !d.invalid;
}
static bool antigravity_config(Edit *e, const char *action, const char *exe) {
    const char *s=e->old?e->old:"{}";
    Document d;
    int root_obj=parse(&d,s);
    Span *v=d.nodes;
    int grp=member(&d,root_obj,"arbiter");
    int scope=!e->old ? 0 : 1;
    char *q=quoted(exe,'\'');
    if (!root_obj) d.invalid=true;
    if (grp && !d.invalid) {
        int event=member(&d,grp,"PreToolUse");
        if (!event || *v[event].start!='[' || event!=grp+2 || v[event].next!=v[grp].next) d.invalid=true;
        else {
            int i=event+1;
            int arr=i<v[event].next ? member(&d,i,"hooks") : 0;
            int k=arr && *v[arr].start=='[' ? arr+1 : 0;
            int cmd=k && k<v[arr].next ? member(&d,k,"command") : 0;
            if (!cmd || v[i].next!=v[event].next || v[k].next!=v[arr].next ||
                !equal(v[member(&d,i,"matcher")],"run_command") ||
                !equal(v[member(&d,k,"type")],"command") || *v[cmd].start!='"') d.invalid=true;
            else {
                size_t len=(size_t)(v[cmd].end-v[cmd].start);
                int code=len>=19 ? v[cmd].end[-2]-'0' : -1;
                char *expected=format("%s hook antigravity --arbiter-owned=%d",q,code);
                char *encoded=quoted(expected,'"');
                if (code<0 || code>1 || strlen(encoded)!=len || memcmp(v[cmd].start,encoded,len)) d.invalid=true;
                free(expected); free(encoded);
                scope=code;
            }
        }
    }
    e->installed=!d.invalid && grp!=0;
    if (!d.invalid && !grp && !strcmp(action,"install")) {
        char *cmd=format("%s hook antigravity --arbiter-owned=%d",q,scope);
        char *encoded=quoted(cmd,'"');
        char *add=format("\"arbiter\":{\"PreToolUse\":[{\"matcher\":\"run_command\","
                         "\"hooks\":[{\"type\":\"command\",\"command\":%s}]}]}%s",
                         encoded,v[root_obj].next>root_obj+1?",":"");
        const char *at=v[root_obj].start+1;
        e->replacement=splice(s,at,at,add); e->change=true;
        free(add); free(encoded); free(cmd);
    } else if (!d.invalid && grp && !strcmp(action,"uninstall")) {
        e->change=true;
        if (scope>=1 || grp!=root_obj+2 || v[grp].next!=v[root_obj].next)
            e->replacement=remove_entry(s,v,root_obj,grp);
    }
    free(d.nodes); free(q);
    return !d.invalid;
}
static bool prepare_edit(Edit *e, const char *action, const char *exe) {
    const char *home=getenv("HOME");
    if (!home || *home!='/') return false;
    bool js=!strcmp(e->agent,"opencode");
    if (js) {
        const char *xdg=getenv("XDG_CONFIG_HOME");
        if (xdg && !*xdg) xdg=NULL;
        path(e->file,sizeof e->file,xdg?xdg:home,
             xdg?"opencode/plugins/arbiter.js":".config/opencode/plugins/arbiter.js");
    } else if (!strcmp(e->agent,"claude")) {
        const char *dir=getenv("CLAUDE_CONFIG_DIR");
        if (dir && !*dir) dir=NULL;
        path(e->file,sizeof e->file,dir?dir:home,dir?"settings.json":".claude/settings.json");
    } else if (!strcmp(e->agent,"codex")) {
        const char *dir=getenv("CODEX_HOME");
        if (dir && !*dir) dir=NULL;
        path(e->file,sizeof e->file,dir?dir:home,dir?"hooks.json":".codex/hooks.json");
    } else if (!strcmp(e->agent,"cursor")) {
        const char *dir=getenv("CURSOR_CONFIG_DIR");
        if (dir && !*dir) dir=NULL;
        path(e->file,sizeof e->file,dir?dir:home,dir?"hooks.json":".cursor/hooks.json");
    } else {
        const char *dir=getenv("GEMINI_CONFIG_DIR");
        if (dir && !*dir) dir=NULL;
        path(e->file,sizeof e->file,dir?dir:home,dir?"hooks.json":".gemini/config/hooks.json");
    }
    if (e->file[0]!='/') return false;
    struct stat st;
    if (!lstat(e->file,&st)) {
        if (!S_ISREG(st.st_mode) || st.st_uid!=getuid()) return false;
        FILE *f=fopen(e->file,"r");
        if (!f) return false;
        e->old=read_text(f); fclose(f);
        if (!e->old) return false;
    } else if (errno!=ENOENT) return false;
    if (!strcmp(e->agent,"cursor")) return cursor_config(e,action,exe);
    if (!strcmp(e->agent,"antigravity")) return antigravity_config(e,action,exe);
    if (!js) return json_config(e,action,exe);
    char *body=plugin(exe);
    e->installed=e->old && !strcmp(e->old,body);
    bool ok=!e->old || e->installed;
    if (ok && !e->old && !strcmp(action,"install")) {
        e->replacement=body; e->change=true;
    } else {
        free(body);
        if (e->installed && !strcmp(action,"uninstall")) e->change=true;
    }
    return ok;
}
static bool write_edit(const Edit *e) {
    // Recheck the original before replacing it. Do not overwrite concurrent edits.
    if (e->old) {
        FILE *f=fopen(e->file,"r");
        if (!f) return false;
        char *current=read_text(f); fclose(f);
        bool same=current && !strcmp(current,e->old);
        free(current);
        if (!same) return false;
    }
    if (!e->replacement) return unlink(e->file)==0;
    char *tmp=format("%s.XXXXXX",e->file);
    for (char *p=tmp+1; *p; p++) if (*p=='/') {
        *p=0; directory(tmp); *p='/';
    }
    int fd=mkstemp(tmp);
    bool ok=fd>=0;
    if (ok) {
        size_t n=strlen(e->replacement);
        ok=write(fd,e->replacement,n)==(ssize_t)n && !fsync(fd);
        if (close(fd)) ok=false;
        if (ok) ok=!(e->old?rename(tmp,e->file):link(tmp,e->file));
        if (!ok || !e->old) unlink(tmp);
    }
    free(tmp); return ok;
}
#include "picker.h"

static int hook_cli(int argc,char **argv) {
    if (argc<3 || argc>4) return 2;
    const char *action=argv[2];
    char exe[PATH_MAX];
    if (proc_pidpath(getpid(),exe,sizeof exe)<=0) DIE("executable");
    if (!strcmp(action,"pick") && argc==4) {
        char pathbuf[PATH_MAX];
        int mask=pick_agents(realpath(argv[3],pathbuf) ? pathbuf : argv[3]);
        if (mask==PICK_ERROR) return 1;
        if (mask==PICK_CANCEL) puts("cancel");
        else for (int i=0;i<AGENT_COUNT;i++) if (mask&(1<<i)) puts(agent_ids[i]);
        return 0;
    }
    if (!strcmp(action,"claude") || !strcmp(action,"codex") || !strcmp(action,"cursor") ||
        !strcmp(action,"antigravity") || !strcmp(action,"rewrite"))
        return hook_payload(action,exe);
    if (strcmp(action,"install") && strcmp(action,"uninstall") && strcmp(action,"status")) return 2;
    Edit edits[]={{.agent="claude"},{.agent="codex"},{.agent="opencode"},
                  {.agent="cursor"},{.agent="antigravity"}};
    int rc=0, selected=0, mask=(1<<AGENT_COUNT)-1;
    if (argc==3 && !strcmp(action,"install") && isatty(0) && isatty(2)) {
        mask=pick_agents(exe);
        if (mask==PICK_ERROR) return 1;
        if (mask<=0) return 0;
    }
    for (int i=0;i<AGENT_COUNT;i++) {
        Edit *e=edits+i;
        if (!(mask&(1<<i)) || (argc==4 && strcmp(argv[3],e->agent))) continue;
        selected++;
        if (!prepare_edit(e,action,exe)) {
            fprintf(stderr,"%s: invalid or conflicting config, left unchanged: %s\n",e->agent,e->file);
            rc=1;
        }
    }
    if (!rc) for (int i=0;i<AGENT_COUNT;i++) {
        Edit *e=edits+i;
        if (!*e->file) continue;
        if (e->change && !write_edit(e)) {
            fprintf(stderr,"could not update %s\n",e->file); rc=1; break;
        }
        bool on=e->change ? e->replacement!=NULL && !strcmp(action,"install") : e->installed;
        printf("%-11s %-12s %s\n",e->agent,on?"installed":"absent",e->file);
        if (on && i==1 && !strcmp(action,"install"))
            puts("Review the new Codex hook with /hooks before use.");
    }
    for (int i=0;i<AGENT_COUNT;i++) { free(edits[i].old); free(edits[i].replacement); }
    return selected?rc:2;
}
