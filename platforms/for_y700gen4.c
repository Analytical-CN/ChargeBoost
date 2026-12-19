/*
 * for_y700gen4.c — 联想 Y700 (TB322FC) 工作实现（原 y700Charge Boost 逻辑）
 *
 * 充电中: 禁用热区(mode=disabled) + 伪装温度(emul_temp) + 解锁 CCL
 * 拔线:   温区恢复 enabled + 清 emul_temp(0)；不碰 CCL（系统自行管理）
 * 纯事件驱动: reapply_ms = 0，插电时写一次即可。
 */
#define CB_NAME         "Charge Boost for Y700gen4"
#define CB_MODEL        "联想 Y700 (TB322FC)"
#define CB_MATCH        "TB322FC"
#define CB_VERSION      "v1.0.0"
#define CB_VERSION_CODE 1
#define CB_DESCRIPTION  "Y700 亮屏快充（事件驱动、无轮询）：充电时禁用热区+伪装温度+解锁充电限流，拔线全部还原。配置: /data/adb/modules/charge_boost/config.prop"
#define CB_REAPPLY_NOTE ""

/* CB_CONFIG_BEGIN
# Charge Boost for Y700gen4 配置 (改完下次插拔充电器生效)
# 1=开启 0=关闭
ENABLE=1

# 温区处理: 1=禁用热区+伪装温度(默认)  2=仅伪装温度, 保持 mode=enabled
ZONE_MODE=1

# 伪装温度 (毫摄氏度, 25000=25C)
FAKE_TEMP_CHG=25000
FAKE_TEMP_BATT=28000
FAKE_TEMP_USB=25000
FAKE_TEMP_AP=30000
CB_CONFIG_END */

/* CB_NOTES_BEGIN
## 原理

充电中（事件驱动，插电写一次）：

1. 7 个热区写 `mode=disabled`（fast-chg-therm / top-chg-therm / usb* / ap-therm / lcm-thermal）
2. 11 个温区写 `emul_temp`（CHG 25℃ / BATT 28℃ / USB 25℃ / AP 30℃，可由 config.prop 改）
3. 解锁 CCL（`charge_control_limit` 写到 max）

拔线还原：温区 `emul_temp=0`、热区 `mode=enabled`，不碰 CCL（系统自行管理）。
触发: NETLINK_KOBJECT_UEVENT 的 `power_supply` battery/usb 事件；无周期轮询。

## ⚠️ 风险声明

- 禁用热区/伪装温度会绕过温控保护，存在过热风险；作者不对任何损失负责，使用即自担风险。
- 实测本机亮屏可达 45W+；异常发烫请拔线或关闭模块。
CB_NOTES_END */

#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <dirent.h>

#include "common.h"
#include "platform_api.h"

#define THERMAL_DIR  "/sys/devices/virtual/thermal"
#define CCL_PATH     "/sys/class/power_supply/battery/charge_control_limit"
#define CCL_MAX_PATH "/sys/class/power_supply/battery/charge_control_limit_max"

#define MAX_ZONES 192

enum {
    CAT_CHG  = 1,
    CAT_BATT = 2,
    CAT_USB  = 4,
    CAT_MISC = 8,
};

typedef struct {
    char path[300];
    char type[64];
    int  cat;
} zone_t;

static zone_t zones[MAX_ZONES];
static int    nzones = 0;

static int  cfg_zone_mode = 1;
static long cfg_fake_chg  = 25000;
static long cfg_fake_batt = 28000;
static long cfg_fake_usb  = 25000;
static long cfg_fake_ap   = 30000;

static int applied = 0;

static int cat_of(const char *t)
{
    static const char *const chg[]  = { "fast-chg-therm", "top-chg-therm", NULL };
    static const char *const batt[] = { "battery", "quiet-therm", "batt-pack-therm",
                                        "batt2-pack-therm", "batt1-therm", "batt2-therm", NULL };
    static const char *const usb[]  = { "usb1-conn-therm", "usb2-conn-therm", "usb", NULL };
    static const char *const misc[] = { "ap-therm", "lcm-thermal", NULL };
    int i;

    for (i = 0; chg[i]; i++)  if (strcmp(t, chg[i]) == 0)  return CAT_CHG;
    for (i = 0; batt[i]; i++) if (strcmp(t, batt[i]) == 0) return CAT_BATT;
    for (i = 0; usb[i]; i++)  if (strcmp(t, usb[i]) == 0)  return CAT_USB;
    for (i = 0; misc[i]; i++) if (strcmp(t, misc[i]) == 0) return CAT_MISC;
    return 0;
}

static void scan_zones(void)
{
    DIR *d;
    struct dirent *de;

    nzones = 0;
    d = opendir(THERMAL_DIR);
    if (!d)
        return;
    while ((de = readdir(d)) && nzones < MAX_ZONES) {
        char tp[360], type[64];
        int cat;

        if (strncmp(de->d_name, "thermal_zone", 12) != 0)
            continue;
        snprintf(tp, sizeof(tp), THERMAL_DIR "/%s/type", de->d_name);
        if (read_trim(tp, type, sizeof(type)) < 0 || !type[0])
            continue;
        cat = cat_of(type);
        if (!cat)
            continue;
        snprintf(zones[nzones].path, sizeof(zones[nzones].path),
                 THERMAL_DIR "/%s", de->d_name);
        snprintf(zones[nzones].type, sizeof(zones[nzones].type), "%s", type);
        zones[nzones].cat = cat;
        nzones++;
    }
    closedir(d);
}

static long zone_fake_temp(int cat)
{
    if (cat == CAT_CHG)  return cfg_fake_chg;
    if (cat == CAT_BATT) return cfg_fake_batt;
    if (cat == CAT_USB)  return cfg_fake_usb;
    return cfg_fake_ap;
}

/* 解锁充电限流 CCL（µA 量级才写，防三代机型单位不同） */
static void unlock_ccl(void)
{
    long ccl_max;
    char v[32];

    ccl_max = read_long(CCL_MAX_PATH, -1);
    if (ccl_max <= 100000)
        return;
    if (read_long(CCL_PATH, -1) == ccl_max)
        return;
    snprintf(v, sizeof(v), "%ld\n", ccl_max);
    write_val(CCL_PATH, v, 0);
}

static int p_init(void)
{
    scan_zones();
    if (nzones == 0) {
        kmsg("[y700gen4] no thermal zones matched\n");
        return -1;
    }
    return 0;
}

static void p_apply(void)
{
    int i;
    char p[360], v[32];

    /* 1. 禁用热区 (ZONE_MODE=1) */
    if (cfg_zone_mode == 1) {
        for (i = 0; i < nzones; i++) {
            if (zones[i].cat & (CAT_CHG | CAT_USB | CAT_MISC)) {
                snprintf(p, sizeof(p), "%s/mode", zones[i].path);
                write_val(p, "disabled\n", 0);
            }
        }
    }

    /* 2. 伪装温度 */
    for (i = 0; i < nzones; i++) {
        long t = zone_fake_temp(zones[i].cat);
        int tries;

        snprintf(p, sizeof(p), "%s/emul_temp", zones[i].path);
        snprintf(v, sizeof(v), "%ld\n", t);
        for (tries = 0; tries < 2; tries++) {
            char off[360], cur[64];

            write_val(p, v, 1);
            snprintf(off, sizeof(off), "%s/temp", zones[i].path);
            if (read_trim(off, cur, sizeof(cur)) == 0 && strcmp(cur, v) == 0)
                break;
            usleep(50000);
        }
    }

    /* 3. 解锁 CCL */
    unlock_ccl();

    if (!applied)
        kmsg("[y700gen4] applied: zones=%d mode=%d\n", nzones, cfg_zone_mode);
    applied = 1;
}

static void p_clear(void)
{
    int i;
    char p[360];

    /* 温区全部还原（无条件 enabled: 这些热区默认均为 enabled） */
    for (i = 0; i < nzones; i++) {
        snprintf(p, sizeof(p), "%s/emul_temp", zones[i].path);
        write_val(p, "0\n", 1);
        if (zones[i].cat & (CAT_CHG | CAT_USB | CAT_MISC)) {
            snprintf(p, sizeof(p), "%s/mode", zones[i].path);
            write_val(p, "enabled\n", 0);
        }
    }
    if (applied)
        kmsg("[y700gen4] cleared: zones=%d\n", nzones);
    applied = 0;
}

static int p_reapply_ms(void)
{
    return 0; /* 纯事件驱动 */
}

static int p_config_kv(const char *k, const char *v)
{
    if (strcmp(k, "ZONE_MODE") == 0) {
        cfg_zone_mode = (strcmp(v, "2") == 0) ? 2 : 1;
        return 1;
    }
    if (strcmp(k, "FAKE_TEMP_CHG") == 0)  { cfg_fake_chg  = strtol(v, NULL, 10); return 1; }
    if (strcmp(k, "FAKE_TEMP_BATT") == 0) { cfg_fake_batt = strtol(v, NULL, 10); return 1; }
    if (strcmp(k, "FAKE_TEMP_USB") == 0)  { cfg_fake_usb  = strtol(v, NULL, 10); return 1; }
    if (strcmp(k, "FAKE_TEMP_AP") == 0)   { cfg_fake_ap   = strtol(v, NULL, 10); return 1; }
    return 0;
}

const struct platform_ops *platform_get(void)
{
    static const struct platform_ops ops = {
        .tag        = "y700gen4",
        .init       = p_init,
        .apply      = p_apply,
        .clear      = p_clear,
        .reapply_ms = p_reapply_ms,
        .config_kv  = p_config_kv,
    };
    return &ops;
}
