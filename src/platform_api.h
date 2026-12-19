/* 平台工作接口：每个机型一个 platforms/for_<机型>.c 实现 platform_get() */
#ifndef CHARGEBOOST_PLATFORM_API_H
#define CHARGEBOOST_PLATFORM_API_H

struct platform_ops {
    /* 标识，仅用于日志/说明，如 "honor_gtpro" */
    const char *tag;

    /* 初始化（扫描节点/校验存在性）；返回 0 成功，<0 失败退出 */
    int  (*init)(void);

    /* 充电开始（及充电中的 uevent / 周期重写）时调用：应用快充解除 */
    void (*apply)(void);

    /* 拔电或进程退出时调用：还原/停止（由平台自行决定做什么） */
    void (*clear)(void);

    /* 充电中周期重写间隔(ms)；0 = 不需要周期重写（纯事件驱动） */
    int  (*reapply_ms)(void);

    /* 解析平台专属 config.prop 键值；返回 1 表示已处理 */
    int  (*config_kv)(const char *k, const char *v);
};

/* 由 platforms/for_<机型>.c 提供 */
const struct platform_ops *platform_get(void);

#endif
