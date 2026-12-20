/*
 * for_example.c — 新机型工作文件模板（复制为 platforms/for_<机型slug>.c 后修改）
 *
 * 规则：
 *   1. 只需要上传这一个 .c 文件，不要改 src/ 和 package.py。
 *   2. 顶部必须填写 CB_NAME / CB_MODEL / CB_MATCH / CB_DESCRIPTION（CB_MATCH 是
 *      ro.product.model，多个用逗号分隔，安装包会据此校验机型）。
 *   3. 实现 platform_get() 返回的钩子：init / apply / clear 必填；
 *      reapply_ms / config_kv 可选（不需要就返回 0/NULL 或留空函数）。
 *   4. CB_CONFIG_BEGIN..END 之间写默认 config.prop 内容（至少 ENABLE=1）。
 *   5. CB_NOTES_BEGIN..END 之间写机型原理、实测数据与风险声明，会拼进模块 README。
 *   6. 只能用 POSIX/C 标准头 + common.h / platform_api.h；不要在代码里执行 shell。
 *   7. 本地验证：python3 package.py --check（静态检查 + -Werror 编译全部平台）
 *   8. 可选 CB_ONESHOT 1：一次性平台（开机执行一次 --apply 就退出，无守护无轮询），
 *      配合 CB_RELOAD_NOTE "重启"；默认常驻监听 uevent。
 *   版本号不写在平台文件里：由发版链版本适配器注入。
 */
#define CB_NAME         "Charge Boost for ExamplePhone"
#define CB_MODEL        "示例机型 (XX-AN00)"
#define CB_MATCH        "XX-AN00"
#define CB_DESCRIPTION  "示例机型亮屏快充说明（一句话）。配置: /data/adb/modules/charge_boost/config.prop"
#define CB_REAPPLY_NOTE ""   /* 需要周期重写时填 "，充电中 1s 重写" 之类 */

/* CB_CONFIG_BEGIN
# Charge Boost for ExamplePhone 配置 (改完下次插拔生效)
ENABLE=1
CB_CONFIG_END */

/* CB_NOTES_BEGIN
## 原理

写清楚你的机型亮屏限流在哪一层、要写哪些节点/值、熄屏和亮屏实测功率。

## ⚠️ 风险声明

写清楚绕过的是什么保护、可能的风险、适用系统版本。
CB_NOTES_END */

#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "common.h"
#include "platform_api.h"

#define NODE_PATH "/sys/class/example/charge_limit"

static int cfg_reapply_ms = 0;

static int p_init(void)
{
    if (access(NODE_PATH, F_OK) != 0) {
        kmsg("[example] %s not found\n", NODE_PATH);
        return -1;
    }
    return 0;
}

static void p_apply(void)
{
    /* 充电开始/充电中周期调用：写入解除限流的节点值 */
    (void)write_val(NODE_PATH, "1\n", 1);
}

static void p_clear(void)
{
    /* 拔电/退出：还原节点（不知道原值就留空或写回默认值） */
    (void)write_val(NODE_PATH, "0\n", 1);
}

static int p_reapply_ms(void)
{
    return cfg_reapply_ms; /* 0 = 纯事件驱动；>0 = 充电中每 N ms 重写 */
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
        .tag        = "example",
        .init       = p_init,
        .apply      = p_apply,
        .clear      = p_clear,
        .reapply_ms = p_reapply_ms,
        .config_kv  = p_config_kv,
    };
    return &ops;
}
