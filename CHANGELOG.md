# Changelog

本文件记录 Charge Boost 的所有重要变更。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [1.0.0] - 2026-12-20

首个公开版本。

### Added

- 公共守护 `chargeboostd`：单进程、无子 shell，`NETLINK_KOBJECT_UEVENT` 监听 `power_supply` 事件触发；
  未充电时阻塞在 `poll()` 零唤醒；平台钩子 `init / apply / clear / reapply_ms / config_kv`。
- **荣耀 GT Pro (PPG-AN00)** 工作文件 `platforms/for_honor_gtpro.c`：
  充电中把 `com.hihonor.iaware` 投给 `iin_thermal` 的 7 项 `user=thermal` 限流票写成 0，
  按 `REAPPLY_MS`（默认 1000ms）重写压回；亮屏充电 12~25W → 27~32W（= 熄屏档）。
- **联想 Y700 (TB322FC)** 工作文件 `platforms/for_y700gen4.c`：
  插电禁用 7 个热区 + 11 个温区 `emul_temp` 伪装 + 解锁 CCL，拔线全部还原；纯事件驱动零轮询。
- 打包器 `package.py` / `build.sh`：扫描 `platforms/for_*.c` 逐个编译并动态生成
  `module.prop` / `service.sh` / `uninstall.sh` / `customize.sh` / `README.md` / `config.prop`，
  输出 `dist/charge_boost_for_<tag>.zip`；支持 `--list`（JSON）、`CB_STRICT=1`（`-Werror`）、
  可移植编译器探测（`CB_NDK` / `ANDROID_NDK_*` / `PATH`）。
- `customize.sh` 安装时校验 `ro.product.model`（`CB_MATCH`），装错机型包直接中止。
- 每机型独立模块 ID：`charge_boost_<机型>`（构建时由 `package.py` 生成，可用 `CB_ID` 覆盖，跨版本固定）；
  不再共用 `charge_boost`，避免模块仓库按 id 聚合串包。
- 自动生成的更新与发布信息：`update_<id>.json`（`version/versionCode/zipUrl/changelog`）随 Release 资产上传，
  `module.prop` 的 `updateJson` 指向 `releases/latest/download/update_<id>.json`；`zipUrl` 指向本机型 zip 的 latest 直链；
  CI 自动生成 Release 正文（机型 ↔ 包对照表）；README 机型表提供永久 latest 下载直链。
- 贡献模板 `templates/for_example.c` 与 `CONTRIBUTING.md`：新增机型只需提交一个 `platforms/for_<机型>.c`。
- GitHub Actions 工作流 `.github/workflows/build.yml`：PR/push 严格编译并上传产物，打 `v*` tag 自动发布 Release。
- 文档与许可：`README.md`、`CHANGELOG.md`、`LICENSE`（GPL-3.0）。
- 升级说明：旧模块 ID `charge_boost` 已废弃（旧 `update/<tag>.json` 已删除），升级请先卸载旧模块再装对应机型独立包。
