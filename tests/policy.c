// Exercise the actual scheduler with synthetic capacity and real socket pairs.
#define main arbiter_cli
#include "../arbiter.c"
#undef main
#include <assert.h>

static int peer[16];
static Job *enqueue(int i, int w, int agent) {
    int pair[2];
    assert(!socketpair(AF_UNIX, SOCK_STREAM, 0, pair));
    peer[i] = pair[1];
    jobs[i] = (Job){.state=QUEUED,.fd=pair[0],.entered=now()-.5+.01*i,
                    .req={.weight=w,.agent=agent,.profile=i+1}};
    return &jobs[i];
}
static void finish(int i) {
    release(&jobs[i],0); close(peer[i]);
}
int main(void) {
    assert(!expensive(128*MIB-1,.499));
    assert(expensive(128*MIB,0));
    assert(expensive(1,.5));
    assert(disposition((History){0},1)==SAMPLE);
    History light={.key=1,.cool=DEMOTE_AFTER,.at=10};
    assert(disposition(light,10+CHEAP_TTL-1)==DIRECT);
    assert(disposition(light,10+CHEAP_TTL)==SAMPLE);
    light.cool=DEMOTE_AFTER-1;
    assert(disposition(light,10)==MANAGE);
    host.cores = 5; budget = 4; memory = 2048;
    // Hold one core. Three younger light jobs can bypass the heavy head,
    // but an infinite stream of new light jobs cannot starve it.
    enqueue(0,1,1); schedule();
    Job *heavy = enqueue(1,4,2);
    for (int i=2;i<=4;i++) {
        enqueue(i,1,i); schedule();
        assert(jobs[i].state==RUNNING && heavy->state==QUEUED);
        finish(i);
    }
    Job *young = enqueue(5,1,5); schedule();
    assert(heavy->skips==3 && young->state==QUEUED);
    finish(0); schedule();
    assert(heavy->state==RUNNING && young->state==QUEUED);
    finish(1); finish(5);

    // Serve an idle agent ahead of a second job from an active agent.
    budget=2;
    enqueue(0,1,1); schedule();
    enqueue(1,1,1); enqueue(2,1,2); schedule();
    assert(jobs[1].state==QUEUED && jobs[2].state==RUNNING);
    finish(0); finish(1); finish(2);

    host.pressure=4;
    Job *j = enqueue(0,4,1); schedule(); assert(j->state==QUEUED);
    host.pressure=1;
    *profile(1,true) = (Profile){.key=1,.count=3,.wall=2,.cpu=1.2,.rss=100*MIB};
    schedule();
    assert(j->state==RUNNING && j->grant.weight==1 && j->grant.ram==164);
    memory=250;
    enqueue(1,1,2); schedule();
    assert(jobs[1].state==QUEUED);
    finish(0); finish(1);
    // At steady state the first process has already consumed 100 MiB of
    // real RAM. 320 MiB still available fits its 64 MiB pad + a 256 MiB job.
    memory=320; budget=3;
    j=enqueue(0,1,1); schedule();
    double t=now();
    j->registered=t;
    observe(j,100*MIB,t);
    Job *next=enqueue(1,1,2);
    assert(remaining(j,t+.249)==164);
    schedule();
    assert(next->state==QUEUED);
    assert(remaining(j,t+.250)==64);
    j->registered=t-.3;
    schedule();
    assert(next->state==RUNNING);
    observe(j,60*MIB,t+1);
    assert(remaining(j,t+1)==104);
    observe(j,0,t+2);
    assert(remaining(j,t+2)==164);
    finish(0); finish(1);

    Job cold={.req={.profile=4444,.weight=4},.registered=1};
    cost(&cold);
    assert(cold.cold && remaining(&cold,1)==2112);
    observe(&cold,200*MIB,1.1);
    assert(remaining(&cold,1.249)==2112);
    assert(remaining(&cold,1.4)==1912);
    observe(&cold,201*MIB,1.7);
    assert(remaining(&cold,1.7)==887);
    observe(&cold,400*MIB,1.8);
    assert(remaining(&cold,1.8)==1712);

    // Huge predictions must saturate instead of wrapping/overflowing int.
    assert(charge(UINT64_MAX,0)==INT_MAX);
    assert(charge(UINT64_MAX-10,0)==INT_MAX);

    // Corrupt profiles.tsv entries (zero key, NaN/Inf, negative, zero wall) are skipped.
    char dir[]="/tmp/arbiter-policy.XXXXXX";
    assert(mkdtemp(dir));
    strlcpy(root,dir,sizeof root);
    char pfile[PATH_MAX];
    path(pfile,sizeof pfile,root,"profiles.tsv");
    FILE *pf=fopen(pfile,"w");
    assert(pf);
    fputs("0000000000000000\t1\t1000\t1.0\t1.0\n"
          "00000000000000aa\t1\tnan\t1.0\t1.0\n"
          "00000000000000bb\t1\tinf\t1.0\t1.0\n"
          "00000000000000cc\t1\t-5\t1.0\t1.0\n"
          "00000000000000dd\t1\t1000\t1.0\t0.0\n"
          "00000000000000ee\t2\t268435456\t1.5\t1.0\n",pf);
    assert(!fclose(pf));
    memset(profiles,0,sizeof profiles);
    database(false,-1);
    assert(!profile(0,false) && !profile(0xaa,false) && !profile(0xbb,false) &&
           !profile(0xcc,false) && !profile(0xdd,false));
    Profile *good=profile(0xee,false);
    assert(good && good->count==2 && good->rss==268435456);
    removefile(dir,NULL,REMOVEFILE_RECURSIVE);

    puts("policy: steady RSS, ramp, missing readings and cold stabilization passed");
    puts("policy: bounded bypass, agent fairness, critical pressure, profiling and RAM passed");
}
