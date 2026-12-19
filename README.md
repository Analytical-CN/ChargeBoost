# Charge Boost

让 Android 设备**亮屏充电也跑满功率**的 KernelSU / Magisk 模块。

一个公共 C 守护骨架（`src/chargeboostd.c`）+ 每个机型一个工作文件（`platforms/for_<机型>.c`）。
每个机型单独打包、独立模块 ID；**新增机型只需提交一个 `platforms/for_<机型>.c`**，不改 `src/`、不改打包脚本。
同一版本号（如 `v1.0.0`）一个 Release 挂全部机型的包，下表“下载”是永久 latest 直链。

## 支持的机型

| 机型 | 模块 ID | 下载（最新版） | 机制摘要 | 实测 |
|---|---|---|---|---|
| 荣耀 GT Pro (PPG-AN00) | `charge_boost_honor_gtpro` | [charge_boost_for_honor_gtpro.zip](https://github.com/Analytical-CN/ChargeBoost/releases/latest/download/charge_boost_for_honor_gtpro.zip) | 充电中把 `com.hihonor.iaware` 投给 `iin_thermal` 的 7 项 thermal 限流票写成 0，每 1s 重写压回 | 亮屏 12~25W → 27~32W（= 熄屏档） |
| 联想 Y700 (TB322FC) | `charge_boost_y700gen4` | [charge_boost_for_y700gen4.zip](https://github.com/Analytical-CN/ChargeBoost/releases/latest/download/charge_boost_for_y700gen4.zip) | 插电禁用热区 + `emul_temp` 伪装温度 + 解锁 CCL；拔线还原 | 亮屏 45W+ |

> 更多机型欢迎按 [CONTRIBUTING.md](CONTRIBUTING.md) 提交工作文件。

## 安装

1. 按上表点对应机型下载（或到 [Releases](../../releases/latest) 选对应文件名）
2. KernelSU / Magisk 管理器里安装并重启（`customize.sh` 会校验 `ro.product.model`，装错包直接中止）
3. 配置在 `/data/adb/modules/charge_boost_<机型>/config.prop`，改完下次插拔充电器生效

> **从旧版升级**：早期版本的模块 ID 是 `charge_boost`（所有机型共用）。请先在管理器里卸载旧 `charge_boost`，再安装本版对应机型的独立包，避免两个模块同时存在。

## 使用

- 默认开启：插上充电器自动生效，拔掉自动还原/停止，不需要手动操作
- 临时关闭：`config.prop` 里 `ENABLE=0` 后重新插拔；或 `kill` 掉 `chargeboostd`
- 卸载：KernelSU / Magisk 管理器里移除模块（`uninstall.sh` 会杀进程并清锁）
- 日志：`adb shell dmesg | grep chargeboost`
- 在线更新：每个包的 `module.prop` 带各自独立 ID 的 `updateJson`（`releases/latest/download/update_charge_boost_<机型>.json`），
  由 CI 自动生成并随 Release 上传；更新器按本机已装模块的 `updateJson` 读取 → 只下载本机型 zip，
  已装用户正常靠模块管理器更新即可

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
package.py build.sh  扫描 platforms/for_*.c 编译并动态生成模块包 / update JSON / Release 正文 -> dist/
```

## 构建

需要 Android NDK（设置 `ANDROID_NDK_HOME`）或任意 aarch64 交叉编译器：

```sh
./build.sh                          # 构建 platforms/for_*.c 全部机型 -> dist/*.zip + update_*.json
./build.sh honor_gtpro              # 只构建指定机型
CB_STRICT=1 ./build.sh              # 加 -Werror
python3 package.py --list           # 输出 JSON（含 id / zip / updateJson）
python3 package.py --release-notes  # 输出 Release 正文（机型 ↔ 包对照表，CI 用）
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
