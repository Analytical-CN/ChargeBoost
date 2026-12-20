# Charge Boost

让 Android 设备**亮屏充电也跑满功率**的 KernelSU / Magisk 模块。

一个公共 C 骨架（`src/chargeboostd.c`：常驻 uevent 监听，或按机型 `CB_ONESHOT 1` 只做开机一次性 `--apply`）
+ 每个机型一个工作文件（`platforms/for_<机型>.c`）。
每个机型单独打包、独立模块 ID；**新增机型只需提交一个 `platforms/for_<机型>.c`**，不改 `src/`、不改打包脚本。
同一版本号（如 `v1.1.0`）一个 Release 挂全部机型的包，下表“下载”是永久 latest 直链。

## 支持的机型

| 机型 | 模块 ID | 下载（最新版） | 机制摘要 | 实测 |
|---|---|---|---|---|
| 荣耀 GT Pro (PPG-AN00) | `charge_boost_honor_gtpro` | [charge_boost_for_honor_gtpro.zip](https://github.com/Analytical-CN/ChargeBoost/releases/latest/download/charge_boost_for_honor_gtpro.zip) | 开机一次性：清零 `com.hihonor.iaware` 的 7 项 `iin_thermal` 限流票，并把节点改为 `root:root 0600` 阻止其重投；**无守护、无轮询** | 亮屏 12~25W → 27~32W（= 熄屏档） |
| 联想 Y700 (TB322FC) | `charge_boost_y700gen4` | [charge_boost_for_y700gen4.zip](https://github.com/Analytical-CN/ChargeBoost/releases/latest/download/charge_boost_for_y700gen4.zip) | 插电禁用热区 + `emul_temp` 伪装温度 + 解锁 CCL；拔线还原 | 亮屏 45W+ |

> 更多机型欢迎按 [CONTRIBUTING.md](CONTRIBUTING.md) 提交工作文件。

## 安装

1. 按上表点对应机型下载（或到 [Releases](../../releases/latest) 选对应文件名）
2. KernelSU / Magisk 管理器里安装并重启（`customize.sh` 会校验 `ro.product.model`，装错包直接中止）
3. 配置在 `/data/adb/modules/charge_boost_<机型>/config.prop`，改完按该包 README 的说明生效（下次插拔/重启）

> **从旧版升级**：早期版本的模块 ID 是 `charge_boost`（所有机型共用）。请先在管理器里卸载旧 `charge_boost`，再安装本版对应机型的独立包，避免两个模块同时存在。

## 使用

- 默认开启：插上充电器自动生效，拔掉自动还原/停止，不需要手动操作
- 临时关闭：`config.prop` 里 `ENABLE=0` 后按包 README 生效；或执行 `chargeboostd --clear`
- 卸载：KernelSU / Magisk 管理器里移除模块（`uninstall.sh` 会停进程、清锁并恢复平台改动）
- 日志：`adb shell dmesg | grep chargeboost`
- 在线更新：每个包的 `module.prop` 带各自独立 ID 的 `updateJson`（`releases/latest/download/update_charge_boost_<机型>.json`），
  由发版链自动生成并随 Release 上传；更新器按本机已装模块的 `updateJson` 读取 → 只下载本机型 zip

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
package.py           打包器（编译/组装/产物清单/Release 正文）
release.sh           发版链入口（dev 通道）
publish.sh           上传链入口（release 通道）
chain                状态与合规检查入口（status / check）
chains/              两条有序行为链：dev.chain / release.chain
scripts/             行为脚本（文件名 = 行为 ID，头部契约块）
lib/                 工程公共库（配置/指纹/构建/GitHub/部署/产物校验）
adapters/version.py  版本适配器（基线/通道/序号）
config/chain.conf    工程配置（本机私有覆盖 config/chain.local.conf，已 gitignore）
```

## 发版与自检

发版/上传走《发版与上传链条规范》的双通道链条，需要框架 runner（不在本仓库内）：
默认 `$HOME/Data/FrameWork/发版链规范及其框架runner`，可用 `CB_FRAMEWORK` 指定目录。

```sh
./chain check                 # 框架注册期合规检查（契约/适配器/回滚声明）
./release.sh                  # dev 链：版本→指纹→构建→打包→本地提交→设备部署→验证（一行 JSON）
./publish.sh                  # release 链：授权→溯源→同步源码→草稿→上传→校验→发布（一行 JSON）
./chain status [dev|release]  # 游标、上次结果、降级/待补做
python3 package.py --check    # 仅静态检查 + -Werror 编译全部平台（CI 用，不写 dist）
```

- `release.sh`：不推送远端；成功后框架只打**本地** tag `dev-v<version>`；产物在 `dist/`，验证记录 `dist/dev-verified.json`。
- `publish.sh`：不重新构建，只提升 dev 验证过的产物（哈希必须与 dev 验证记录一致）；先建草稿 Release，
  上传 zip 与 `update_<id>.json` 并逐项校验哈希后再发布；成功后框架打 `v<version>` tag 并推送。
- 凭据：`GH_TOKEN`（或 `GITHUB_TOKEN`），或在 `config/chain.local.conf` 设置 `CB_GH_TOKEN_FILE`；
  真机部署在 `config/chain.local.conf` 设置 `CB_DEPLOY_TARGETS`（`tag=serial` 逗号分隔，留空则跳过设备部署）。
- 详细步骤、回滚语义与版本维护见 [CONTRIBUTING.md](CONTRIBUTING.md)。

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
