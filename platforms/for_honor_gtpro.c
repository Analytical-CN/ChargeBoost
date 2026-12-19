/*
 * for_honor_gtpro.c — 荣耀 GT Pro (PPG-AN00 / MagicOS 11) 工作实现
 *
 * 闸门: com.hihonor.iaware 的 thermal-core-th 线程向
 *   /sys/class/hw_power/interface/iin_thermal 投 user=thermal 的限流票：
 *   亮屏 lvc 0#4000 / sc 0#6500 / sc 1#6500 / hsc 0#6500 / hsc 1#6500 /
 *        dcp 2#1500 / dcp 3#1300 → 约 25W（43℃时更低）
 *   熄屏 同一线程把票撤成 0 → 约 32W
 * 本工作文件在充电中把 7 项 thermal 票持续写成 0；iaware 会重投票，
 * 所以靠 reapply_ms 周期重写压回。不监控温度（风险见 README）。
 */
#define CB_NAME         "Charge Boost for honorGTpro"
#define CB_MODEL        "荣耀 GT Pro (PPG-AN00)"
#define CB_MATCH        "PPG-AN00"
#define CB_VERSION      "v1.0.0"
#define CB_VERSION_CODE 1
#define CB_DESCRIPTION  "荣耀 GT Pro 亮屏快充：充电时清零 iaware 的 thermal 限流票，亮屏达熄屏同档功率；不监控温度（风险见 README）。配置: /data/adb/modules/charge_boost/config.prop"
#define CB_REAPPLY_NOTE "，充电中 1s 重写"

/* CB_CONFIG_BEGIN
# Charge Boost for honorGTpro 配置 (改完下次插拔充电器生效)
# 1=开启 0=关闭
ENABLE=1

# 充电中重写 thermal 票的间隔(毫秒) 200~60000，默认 1000
REAPPLY_MS=1000
CB_CONFIG_END */

/* CB_NOTES_BEGIN
## 原理

亮屏充电限流不是 ADSP 的 `screen_state`（0x207），而是 `com.hihonor.iaware` 的
`thermal-core-th` 线程向 `/sys/class/hw_power/interface/iin_thermal` 投的限流票：

- 亮屏：`thermal lvc 0#4000`、`sc 0#6500`、`sc 1#6500`、`hsc 0#6500`、`hsc 1#6500`、
  `dcp 2#1500`、`dcp 3#1300` → 实测约 12~25W（温度越高越低）
- 熄屏：同一线程撤票(0) → 实测约 32W

本工作文件在**充电中**把这 7 项 `user=thermal` 的票持续写成 0，亮屏充电功率即与熄屏同档。
触发器为 NETLINK_KOBJECT_UEVENT（`power_supply` 插拔/状态事件）；iaware 会按屏幕/温度重新投票，
所以充电中每 `REAPPLY_MS`（默认 1s）重写一次压回去；未充电时 `poll()` 无限阻塞，零唤醒。

## ⚠️ 风险声明

- **本模块不监控温度，直接绕过了 iaware 的温控限流投票。** 亮屏快充时电池/充电器温度可能高于
  系统默认策略下的温度，存在过热、加速电池老化、触发硬件保护甚至损坏设备的风险。
  作者不对任何直接或间接损失负责，使用即自担风险。
- 实测本机 90W PPS 充电器下亮屏约 27W、熄屏/高温约 32W，电池温度 35~43℃；这不代表所有充电器、
  所有环境温度下都安全。高温环境、边充边玩重载游戏时尤其要留意机身温度，异常发烫请拔线或关闭模块。
- 仅适配荣耀 GT Pro（PPG-AN00）MagicOS 11.0.0.109；其它机型节点可能不同，不要照搬。
- 卸载/停止后，本模块留下的 0 票会在下次亮灭屏或重新插拔时由系统重新投票恢复。
CB_NOTES_END */

#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <errno.h>

#include "common.h"
#include "platform_api.h"

#define IIN_PATH "/sys/class/hw_power/interface/iin_thermal"

/* 格式: user type index#value */
static const char *const VOTES[] = {
    "thermal lvc 0#0\n",
    "thermal sc 0#0\n",
    "thermal sc 1#0\n",
    "thermal hsc 0#0\n",
    "thermal hsc 1#0\n",
    "thermal dcp 2#0\n",
    "thermal dcp 3#0\n",
};
#define NVOTES ((int)(sizeof(VOTES) / sizeof(VOTES[0])))

static int cfg_reapply_ms = 1000;
static int applied = 0;

static int p_init(void)
{
    if (access(IIN_PATH, F_OK) != 0) {
        kmsg("[honor_gtpro] %s not found: %s\n", IIN_PATH, strerror(errno));
        return -1;
    }
    return 0;
}

static void p_apply(void)
{
    int i, ok = 0;

    for (i = 0; i < NVOTES; i++) {
        if (write_val(IIN_PATH, VOTES[i], 1) == 0)
            ok++;
    }
    if (!applied) {
        if (ok == NVOTES)
            kmsg("[honor_gtpro] applied: votes_cleared=%d/%d\n", ok, NVOTES);
        else
            kmsg("[honor_gtpro] apply partial: votes_cleared=%d/%d\n", ok, NVOTES);
    }
    applied = 1;
}

static void p_clear(void)
{
    if (applied)
        kmsg("[honor_gtpro] stopped (votes left to system)\n");
    applied = 0;
}

static int p_reapply_ms(void)
{
    return cfg_reapply_ms;
}

static int p_config_kv(const char *k, const char *v)
{
    if (strcmp(k, "REAPPLY_MS") == 0) {
        long ms = strtol(v, NULL, 10);
        if (ms < 200)   ms = 200;
        if (ms > 60000) ms = 60000;
        cfg_reapply_ms = (int)ms;
        return 1;
    }
    return 0;
}

const struct platform_ops *platform_get(void)
{
    static const struct platform_ops ops = {
        .tag        = "honor_gtpro",
        .init       = p_init,
        .apply      = p_apply,
        .clear      = p_clear,
        .reapply_ms = p_reapply_ms,
        .config_kv  = p_config_kv,
    };
    return &ops;
}
