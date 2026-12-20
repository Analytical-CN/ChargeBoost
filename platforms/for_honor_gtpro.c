/*
 * for_honor_gtpro.c — 荣耀 GT Pro (PPG-AN00 / MagicOS 11) 工作实现
 *
 * 无常驻、无轮询：开机由 service.sh 执行一次 `chargeboostd --apply` 后退出。
 *
 * 闸门: com.hihonor.iaware (uid=system=1000) 的 thermal-core-th 线程向
 *   /sys/class/hw_power/interface/iin_thermal 投 user=thermal 的限流票：
 *   亮屏 lvc 0#4000 / sc 0#6500 / sc 1#6500 / hsc 0#6500 / hsc 1#6500 /
 *        dcp 2#1500 / dcp 3#1300 → 约 25W（43℃时更低）
 *   熄屏 同一线程把票撤成 0 → 约 32W
 *
 * 一次性的做法（不再每秒重写）：
 *   1. 先把 7 项 thermal 票写成 0，清掉残留限流；
 *   2. 再把 iin_thermal 节点从原厂 `system:system 0666` 改成 `root:root 0600`：
 *      iaware 以 system(1000) 运行，之后再也写不进限流票；root 的模块仍可写。
 *   sysfs 权限重启即复位，所以每次开机由 service.sh 再执行一次 --apply；
 *   卸载/--clear 把节点恢复为 system:system 0666，iaware 会重新投票恢复原厂限流。
 *   不监控温度（风险见 README）。
 */
#define CB_NAME         "Charge Boost for honorGTpro"
#define CB_MODEL        "荣耀 GT Pro (PPG-AN00)"
#define CB_MATCH        "PPG-AN00"
#define CB_DESCRIPTION  "荣耀 GT Pro 亮屏快充（无守护、无轮询）：开机一次性锁 iin_thermal 权限并清零 iaware 的 thermal 限流票，亮屏达熄屏同档功率；不监控温度（风险见 README）。配置: 模块目录/config.prop"
#define CB_REAPPLY_NOTE ""
#define CB_ONESHOT      1
#define CB_RELOAD_NOTE  "重启"

/* CB_CONFIG_BEGIN
# Charge Boost for honorGTpro 配置 (改完重启生效)
# 1=开启 0=关闭
ENABLE=1
CB_CONFIG_END */

/* CB_NOTES_BEGIN
## 原理

亮屏充电限流不是 ADSP 的 `screen_state`（0x207），而是 `com.hihonor.iaware` 的
`thermal-core-th` 线程向 `/sys/class/hw_power/interface/iin_thermal` 投的限流票：

- 亮屏：`thermal lvc 0#4000`、`sc 0#6500`、`sc 1#6500`、`hsc 0#6500`、`hsc 1#6500`、
  `dcp 2#1500`、`dcp 3#1300` → 实测约 12~25W（温度越高越低）
- 熄屏：同一线程撤票(0) → 实测约 32W

本工作文件**不在充电中常驻或轮询**。开机时 `service.sh` 执行一次 `chargeboostd --apply`：

1. 把这 7 项 `user=thermal` 的票写成 0；
2. 把 `/sys/class/hw_power/interface/iin_thermal` 的 owner/mode 从原厂 `system:system 0666`
   改成 `root:root 0600`。iaware 以 system(1000) 运行，之后投不进来（写入被权限拒绝），
   票保持 0；root 的模块仍可写。亮屏充电功率即与熄屏同档。

执行完进程退出：**没有常驻守护、没有轮询、不充电时开销为 0**。
sysfs 权限在重启后复位为原厂值，因此每次开机 `service.sh` 自动重设一次；
关闭（`ENABLE=0`）或卸载后执行 `chargeboostd --clear` / `uninstall.sh` 恢复 `system:system 0666`，
iaware 下一次投票即可回到原厂限流。运行中 iaware 进程重启也不影响（权限仍然锁着）。

## ⚠️ 风险声明

- **本模块不监控温度，直接绕过了 iaware 的温控限流投票。** 亮屏快充时电池/充电器温度可能高于
  系统默认策略下的温度，存在过热、加速电池老化、触发硬件保护甚至损坏设备的风险。
  作者不对任何直接或间接损失负责，使用即自担风险。
- 实测本机 90W PPS 充电器下亮屏约 27W、熄屏/高温约 32W，电池温度 35~43℃；这不代表所有充电器、
  所有环境温度下都安全。高温环境、边充边玩重载游戏时尤其要留意机身温度，异常发烫请拔线或关闭模块。
- 仅适配荣耀 GT Pro（PPG-AN00）MagicOS 11.0.0.109；其它机型节点/权限可能不同，不要照搬。
CB_NOTES_END */

#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <errno.h>
#include <sys/stat.h>

#include "common.h"
#include "platform_api.h"

#define IIN_PATH "/sys/class/hw_power/interface/iin_thermal"

/* 原厂权限（本机实测）：system(1000):system(1000) 0666 */
#define IIN_ORIG_UID   1000
#define IIN_ORIG_GID   1000
#define IIN_ORIG_MODE  0666
/* 锁定权限：root:root 0600（iaware 是 system uid，写不进来；root 的模块仍可写） */
#define IIN_LOCK_UID   0
#define IIN_LOCK_GID   0
#define IIN_LOCK_MODE  0600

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
    struct stat st;

    /* 1. 先清票：此时节点是原厂 0666（或上次的 root 0666），root 可写。
     *    write_val(..., 1) 会先 chmod 0666，即使上次已锁定也能解锁后写入。 */
    for (i = 0; i < NVOTES; i++) {
        if (write_val(IIN_PATH, VOTES[i], 1) == 0)
            ok++;
    }
    if (ok != NVOTES)
        kmsg("[honor_gtpro] apply partial: votes_cleared=%d/%d\n", ok, NVOTES);

    /* 2. 锁节点：root:root 0600，阻止 system(1000) 的 iaware 之后再投限流票。
     *    (先清票再锁：保证清票这一步永远不依赖 root 对只读节点的写权限) */
    if (chown(IIN_PATH, (uid_t)IIN_LOCK_UID, (gid_t)IIN_LOCK_GID) != 0 ||
        chmod(IIN_PATH, IIN_LOCK_MODE) != 0) {
        kmsg("[honor_gtpro] lock failed (chown/chmod): %s (votes=%d/%d, iaware 仍会重投)\n",
             strerror(errno), ok, NVOTES);
        return;
    }
    if (stat(IIN_PATH, &st) == 0 &&
        st.st_uid == IIN_LOCK_UID && (st.st_mode & 0777) == IIN_LOCK_MODE) {
        kmsg("[honor_gtpro] applied: votes_cleared=%d/%d lock=root:root 0600 (no daemon, no polling)\n",
             ok, NVOTES);
    } else {
        kmsg("[honor_gtpro] lock verify failed\n");
    }
}

static void p_clear(void)
{
    /* 恢复原厂权限，让 iaware 重新投票（下一次亮屏/温度变化即回到原厂限流） */
    if (chown(IIN_PATH, (uid_t)IIN_ORIG_UID, (gid_t)IIN_ORIG_GID) != 0 ||
        chmod(IIN_PATH, IIN_ORIG_MODE) != 0) {
        kmsg("[honor_gtpro] restore failed: %s\n", strerror(errno));
        return;
    }
    kmsg("[honor_gtpro] restored: owner=system mode=0666 (iaware can vote again)\n");
}

/* 无常驻、无轮询：service.sh 只执行一次 --apply 后退出 */
static int p_reapply_ms(void)
{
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
        .config_kv  = NULL,
    };
    return &ops;
}
