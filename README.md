# Charge Boost

让 Android 设备**亮屏充电也跑满功率**的 KernelSU / Magisk 模块。

一个公共 C 守护骨架（`src/chargeboostd.c`）+ 每个机型一个工作文件（`platforms/for_<机型>.c`）。
每个机型单独打包；**新增机型只需提交一个 `platforms/for_<机型>.c`**，不改 `src/`、不改打包脚本。

## 支持的机型

| 机型 | 下载包 | 机制摘要 | 实测 |
|---|---|---|---|
| 荣耀 GT Pro (PPG-AN00) | `charge_boost_for_honor_gtpro.zip` | 充电中把 `com.hihonor.iaware` 投给 `iin_thermal` 的 7 项 thermal 限流票写成 0，每 1s 重写压回 | 亮屏 12~25W → 27~32W（= 熄屏档） |
| 联想 Y700 (TB322FC) | `charge_boost_for_y700gen4.zip` | 插电禁用热区 + `emul_temp` 伪装温度 + 解锁 CCL；拔线还原 | 亮屏 45W+ |

> 更多机型欢迎按 [CONTRIBUTING.md](CONTRIBUTING.md) 提交工作文件。

## 安装

1. 到 [Releases](../../releases/latest) 下载对应机型的 `charge_boost_for_<tag>.zip`
2. KernelSU / Magisk 管理器里安装并重启（`customize.sh` 会校验 `ro.product.model`，装错包直接中止）
3. 配置在 `/data/adb/modules/charge_boost/config.prop`，改完下次插拔充电器生效

## 使用

- 默认开启：插上充电器自动生效，拔掉自动还原/停止，不需要手动操作
- 临时关闭：`config.prop` 里 `ENABLE=0` 后重新插拔；或 `kill` 掉 `chargeboostd`
- 卸载：KernelSU / Magisk 管理器里移除模块（`uninstall.sh` 会杀进程并清锁）
- 日志：`adb shell dmesg | grep chargeboost`
- 在线更新：`module.prop` 已带 `updateJson`（`update/<机型>.json`），支持 updateJson 的模块管理器可直接检查更新

## 目录结构

```
src/                 公共骨架（所有机型共用，不感知具体节点）
  chargeboostd.c     netlink uevent 触发 / poll / 锁 / kmsg / config
  common.h  platform_api.h
  *.in               模块模板（README / service.sh / uninstall.sh / customize.sh）
platforms/           每个机型一个工作文件（元数据/默认配置/说明内嵌在文件顶部）
  for_honor_gtpro.c
  for_y700gen4.c
templates/           新机型模板 for_example.c
package.py build.sh  扫描 platforms/for_*.c 编译并动态生成模块包 -> dist/
```

## 构建

需要 Android NDK（设置 `ANDROID_NDK_HOME`）或任意 aarch64 交叉编译器：

```sh
./build.sh                    # 构建 platforms/for_*.c 全部机型 -> dist/*.zip
./build.sh honor_gtpro        # 只构建指定机型
CB_STRICT=1 ./build.sh        # 加 -Werror
python3 package.py --list     # 输出 JSON（CI matrix 用）
```

没有 NDK 时可用 `CB_NDK=/path/to/compiler ./build.sh` 指定编译器。

## 贡献新机型

见 [CONTRIBUTING.md](CONTRIBUTING.md) 与模板 [templates/for_example.c](templates/for_example.c)。

## ⚠️ 风险声明

本项目的所有工作文件都**绕过厂商的温控/限流策略**，充电时可能导致机身温度高于系统默认策略，
存在过热、加速电池老化、触发硬件保护甚至损坏设备的风险。作者不对任何直接或间接损失负责。
每个机型的模块 README 里有该机型的具体风险说明，使用前务必阅读；异常发烫请立即拔线或关闭模块。

## 变更记录

见 [CHANGELOG.md](CHANGELOG.md)。

## 许可

[GPL-3.0](LICENSE) © Analytical-CN
