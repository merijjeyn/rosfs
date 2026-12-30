/* Loaded before `rosfs mount`: the machine seems to be paused for 5 seconds right before the second request
   that is read once the file $ASLEEP is there. After 10 the unanswered ping alone would tell.
   As on Cubicle, seen there: afterwards only the wall clock is ahead, CLOCK_BOOTTIME has stood still. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

static volatile long ahead;

int clock_gettime(clockid_t which, struct timespec *t) {
    static int (*real)(clockid_t, struct timespec *);
    if (!real) real = dlsym(RTLD_NEXT, "clock_gettime");
    int r = real(which, t);
    if (which == CLOCK_REALTIME) t->tv_sec += ahead;
    return r;
}

ssize_t read(int fd, void *to, size_t room) {
    static ssize_t (*real)(int, void *, size_t);
    static int seen;
    if (!real) real = dlsym(RTLD_NEXT, "read");
    /* Only requests are read with so much room. */
    if (room > 1 << 20 && seen == 1) { ahead += 5; seen = 2; }
    ssize_t got = real(fd, to, room);
    if (room > 1 << 20 && got > 0 && seen == 0 && access(getenv("ASLEEP"), F_OK) == 0) seen = 1;
    return got;
}
