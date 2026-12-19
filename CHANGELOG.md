# Changelog

本文件记录 Charge Boost 的所有重要变更。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [1.0.0] - 2026-12-19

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
- 贡献模板 `templates/for_example.c` 与 `CONTRIBUTING.md`：新增机型只需提交一个 `platforms/for_<机型>.c`。
- GitHub Actions 工作流 `.github/workflows/build.yml`：PR/push 严格编译并上传产物，打 `v*` tag 自动发布 Release。
- 文档与许可：`README.md`、`CHANGELOG.md`、`LICENSE`（GPL-3.0）。
