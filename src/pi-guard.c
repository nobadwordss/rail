// Executed by the dynamic loader before Node starts. Tool children get neither
// the bootstrap descriptors nor access to the parent process's memory via procfs.
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/prctl.h>
#include <unistd.h>

static void preserve(int fd, const char *variable) {
    char number[32];
    int copy = fcntl(fd, F_DUPFD_CLOEXEC, 32);
    if (copy < 0 || dup2(STDOUT_FILENO, fd) < 0) _exit(125);
    snprintf(number, sizeof number, "%d", copy);
    if (setenv(variable, number, 1) < 0) _exit(125);
}

__attribute__((constructor)) static void protect_pi(void) {
    if (prctl(PR_SET_DUMPABLE, 0L, 0L, 0L, 0L) < 0 || unsetenv("LD_PRELOAD") < 0) _exit(125);
    preserve(STDIN_FILENO, "SRT_PI_BOOT");
    preserve(STDERR_FILENO, "SRT_PI_WIRE");
}
