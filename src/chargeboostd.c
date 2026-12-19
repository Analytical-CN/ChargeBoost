/*
 * chargeboostd — Charge Boost 公共守护（各机型共用，不感知具体节点）
 *
 * 结构（仿 y700chargeboostd 的设计）：
 *   - 单进程、无子进程、无 shell；常驻阻塞在 poll()
 *   - 主触发器: NETLINK_KOBJECT_UEVENT 监听 power_supply 的 battery/usb 事件（插拔/状态变化）
 *   - 充电中若平台需要（reapply_ms > 0）按该间隔重写；未充电时无限阻塞，零唤醒
 *   - 具体"做什么"由 platforms/for_<机型>.c 的 platform_get() 提供
 *
 * 用法:
 *   chargeboostd               常驻监听
 *   chargeboostd --apply       按当前配置应用一次后退出（测试用）
 *   chargeboostd --clear       还原/停止一次后退出（测试/卸载用）
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <stdarg.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <signal.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/file.h>
#include <linux/netlink.h>

#include "common.h"
#include "platform_api.h"

#define LOCK_PATH "/data/local/tmp/charge_boost.lock"
#define STATUS_PATH "/sys/class/power_supply/battery/status"

char g_moddir[512] = "/data/adb/modules/charge_boost";
int  g_enable = 1;

static volatile sig_atomic_t g_stop = 0;

void kmsg(const char *fmt, ...)
{
    char buf[512];
    va_list ap;
    int fd, n;

    va_start(ap, fmt);
    n = snprintf(buf, sizeof(buf), "chargeboost: ");
    if (n < 0 || n >= (int)sizeof(buf)) { va_end(ap); return; }
    vsnprintf(buf + n, sizeof(buf) - n, fmt, ap);
    va_end(ap);

    fd = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
    if (fd < 0)
        return;
    (void)write(fd, buf, strlen(buf));
    close(fd);
}

int read_trim(const char *path, char *out, size_t n)
{
    int fd;
    ssize_t r;

    if (n == 0)
        return -1;
    fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return -1;
    r = read(fd, out, n - 1);
    close(fd);
    if (r < 0)
        return -1;
    out[r] = '\0';
    while (r > 0 && (out[r - 1] == '\n' || out[r - 1] == '\r' ||
                     out[r - 1] == ' '  || out[r - 1] == '\t'))
        out[--r] = '\0';
    return 0;
}

int write_val(const char *path, const char *val, int do_chmod)
{
    int fd;
    size_t len;
    ssize_t w;

    if (do_chmod)
        (void)chmod(path, 0666);
    fd = open(path, O_WRONLY | O_CLOEXEC);
    if (fd < 0)
        return -1;
    len = strlen(val);
    w = write(fd, val, len);
    close(fd);
    return (w == (ssize_t)len) ? 0 : -1;
}

long read_long(const char *path, long def)
{
    char b[64];
    char *end;
    long v;

    if (read_trim(path, b, sizeof(b)) < 0 || !b[0])
        return def;
    v = strtol(b, &end, 10);
    if (end == b)
        return def;
    return v;
}

/* 模块目录 = 可执行文件所在目录（安装在 /data/adb/modules/<id>/ 下） */
static void resolve_moddir(void)
{
    char exe[512];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);

    if (n <= 0)
        return;
    exe[n] = '\0';
    {
        char *p = strrchr(exe, '/');
        if (p && p != exe) {
            *p = '\0';
            snprintf(g_moddir, sizeof(g_moddir), "%s", exe);
        }
    }
}

/* 读 config.prop：公共键 ENABLE/ENABLE_THERMAL_BYPASS 在此处理，其余交平台 */
static void load_config(const struct platform_ops *ops)
{
    char path[600];
    FILE *f;
    char line[256];

    g_enable = 1;
    snprintf(path, sizeof(path), "%s/config.prop", g_moddir);
    f = fopen(path, "re");
    if (!f)
        return;
    while (fgets(line, sizeof(line), f)) {
        char *k, *v, *p;
        size_t l = strlen(line);

        while (l > 0 && (line[l - 1] == '\n' || line[l - 1] == '\r'))
            line[--l] = '\0';
        if (line[0] == '#' || line[0] == '\0')
            continue;
        k = line;
        p = strchr(line, '=');
        if (!p)
            continue;
        *p = '\0';
        v = p + 1;

        if (strcmp(k, "ENABLE") == 0 || strcmp(k, "ENABLE_THERMAL_BYPASS") == 0) {
            g_enable = (strcmp(v, "0") == 0) ? 0 : 1;
        } else if (ops->config_kv) {
            (void)ops->config_kv(k, v);
        }
    }
    fclose(f);
}

static int is_charging(void)
{
    char st[64];

    if (read_trim(STATUS_PATH, st, sizeof(st)) < 0)
        return 0;
    return strcasecmp(st, "Charging") == 0;
}

static void on_signal(int sig)
{
    (void)sig;
    g_stop = 1;
}

int main(int argc, char **argv)
{
    const struct platform_ops *ops;
    int nl;
    int lock_fd;
    int last_chg = -1;
    int apply_only = 0, clear_only = 0;

    if (argc > 1) {
        if (strcmp(argv[1], "--apply") == 0 || strcmp(argv[1], "--force-apply") == 0)
            apply_only = 1;
        else if (strcmp(argv[1], "--clear") == 0)
            clear_only = 1;
    }

    resolve_moddir();
    ops = platform_get();
    if (!ops || !ops->init || !ops->apply) {
        kmsg("platform not available\n");
        return 1;
    }
    if (ops->init() < 0) {
        kmsg("[%s] init failed (nodes not found?)\n", ops->tag);
        return 1;
    }
    load_config(ops);

    if (apply_only) {
        if (g_enable)
            ops->apply();
        return 0;
    }
    if (clear_only) {
        ops->clear();
        return 0;
    }

    /* 单实例锁 */
    lock_fd = open(LOCK_PATH, O_RDWR | O_CREAT | O_CLOEXEC, 0600);
    if (lock_fd >= 0 && flock(lock_fd, LOCK_EX | LOCK_NB) != 0) {
        kmsg("another instance is running, exit\n");
        return 0;
    }

    /* 信号: 禁用 SA_RESTART，让阻塞的 poll/recv 能被打断 */
    {
        struct sigaction sa;
        memset(&sa, 0, sizeof(sa));
        sa.sa_handler = on_signal;
        sigemptyset(&sa.sa_mask);
        sa.sa_flags = 0;
        sigaction(SIGTERM, &sa, NULL);
        sigaction(SIGINT, &sa, NULL);
        signal(SIGHUP, SIG_IGN);
    }

    /* 事件套接字: netlink uevent */
    nl = socket(AF_NETLINK, SOCK_DGRAM | SOCK_CLOEXEC, NETLINK_KOBJECT_UEVENT);
    if (nl < 0) {
        kmsg("socket netlink failed: %s\n", strerror(errno));
        return 1;
    }
    {
        struct sockaddr_nl sa;
        memset(&sa, 0, sizeof(sa));
        sa.nl_family = AF_NETLINK;
        sa.nl_groups = 1; /* KOBJ_UEVENT */
        if (bind(nl, (struct sockaddr *)&sa, sizeof(sa)) < 0) {
            kmsg("bind netlink failed: %s\n", strerror(errno));
            close(nl);
            return 1;
        }
    }

    /* 启动即同步一次 */
    last_chg = is_charging();
    if (last_chg && g_enable)
        ops->apply();
    else if (!last_chg)
        ops->clear();
    kmsg("started: tag=%s charging=%d enable=%d reapply_ms=%d\n",
         ops->tag, last_chg, g_enable, ops->reapply_ms ? ops->reapply_ms() : 0);

    while (!g_stop) {
        struct pollfd pfd;
        int rm = (ops->reapply_ms ? ops->reapply_ms() : 0);
        int pr;

        pfd.fd = nl;
        pfd.events = POLLIN;
        pfd.revents = 0;

        /* 充电中且平台需要 → 定时重写；否则无限阻塞（零唤醒） */
        pr = poll(&pfd, 1, (last_chg && g_enable && rm > 0) ? rm : -1);
        if (g_stop)
            break;
        if (pr < 0) {
            if (errno == EINTR)
                continue;
            break;
        }
        if (pr == 0) {
            if (last_chg && g_enable)
                ops->apply();
            continue;
        }

        /* 读走本轮所有 uevent，仅关心 power_supply 的 battery/usb 事件 */
        {
            int trigger = 0;
            for (;;) {
                char buf[8192];
                ssize_t n = recv(nl, buf, sizeof(buf) - 1, MSG_DONTWAIT);

                if (n <= 0)
                    break;
                buf[n] = '\0';
                if (!strstr(buf, "power_supply"))
                    continue;
                if (!strstr(buf, "battery") && !strstr(buf, "usb"))
                    continue;
                trigger = 1;
            }
            if (trigger) {
                int chg = is_charging();

                if (chg != last_chg) {
                    last_chg = chg;
                    load_config(ops);
                    if (chg && g_enable)
                        ops->apply();
                    else if (!chg)
                        ops->clear();
                } else if (chg && g_enable) {
                    ops->apply();
                }
            }
        }
    }

    ops->clear();
    close(nl);
    if (lock_fd >= 0)
        close(lock_fd);
    return 0;
}
