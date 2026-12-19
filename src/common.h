/* 公共工具：由 chargeboostd.c 实现，供各平台工作文件使用 */
#ifndef CHARGEBOOST_COMMON_H
#define CHARGEBOOST_COMMON_H

#include <stddef.h>

/* 运行日志：写 /dev/kmsg，前缀 "chargeboost: " */
void kmsg(const char *fmt, ...);

/* 读文本并去掉尾部空白，成功返回 0 */
int read_trim(const char *path, char *out, size_t n);

/* 写文本；do_chmod=1 时先 chmod 0666。成功返回 0 */
int write_val(const char *path, const char *val, int do_chmod);

/* 读十进制整数，失败返回 def */
long read_long(const char *path, long def);

/* 模块目录（由 /proc/self/exe 推导），config.prop 在其下 */
extern char g_moddir[512];

/* 公共 ENABLE 开关（config.prop 的 ENABLE=0/1） */
extern int g_enable;

#endif
