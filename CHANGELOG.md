# Changelog

本文件记录 Charge Boost 的所有重要变更。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [1.1.0] - 2026-12-21

### Changed

- **荣耀 GT Pro (PPG-AN00)** 改为**无守护、无轮询**的一次性方案（`CB_ONESHOT 1`）：
  开机 `service.sh` 执行一次 `chargeboostd --apply` 后退出——先把 `iin_thermal` 的 7 项 thermal 限流票清 0，
  再把 `/sys/class/hw_power/interface/iin_thermal` 的 owner/mode 从 `system:system 0666` 改为
  `root:root 0600`，以 `system(1000)` 运行的 `com.hihonor.iaware` 之后写不进来，票保持 0。
  不再有常驻进程、不再每秒重写，不充电/充电时均无常驻开销；sysfs 权限重启复位，开机脚本自动重设。
  关闭或卸载时 `chargeboostd --clear` / `uninstall.sh` 恢复 `system:system 0666`；
  `config.prop` 去掉 `REAPPLY_MS`，`ENABLE` 改完重启生效。版本升 v1.1.0（versionCode 由发版链版本号派生为 10100）。
- 打包器支持 `CB_ONESHOT 1`（生成一次性 `service.sh`，模板 `src/service_oneshot.sh.in`）与
  `CB_RELOAD_NOTE`（README 生效提示）；`uninstall.sh` 增加 `chargeboostd --clear` 兜底还原平台改动。
- **发版与上传链条按《发版与上传链条规范》重写**（双通道）：
  - 新增工程侧目录 `scripts/`（19 个带契约头的行为脚本，含回滚行为）、`chains/`（`dev.chain` / `release.chain`）、
    `adapters/version.py`（版本适配器：dev `x.y.z-dev.N` / release `x.y.z`）、`lib/`（配置/指纹/构建/GitHub/部署/产物校验）、
    `config/chain.conf`（私有覆盖 `chain.local.conf` gitignore）。
  - 对外入口 `release.sh`（dev 发版链：`resolve-version→fingerprint→build→package→commit→deploy→verify`）、
    `publish.sh`（release 上传链：`resolve-version→verify-authorization→verify-provenance→git-sync→release-upsert→assets-upload→verify-assets→publish`）、
    `chain status|check`；stdout 仅一行 JSON，日志走 stderr 与 `.framework/` 落盘。
  - release 链不重新构建，只提升 dev 验证产物：`verify-provenance` 校验哈希与 `dist/dev-verified.json` 及 HEAD 一致；
    草稿 Release → 上传 → 逐项哈希校验 → 发布；失败按行为 `@rollback` 逆序回滚（设备还原、草稿/资产清理）。
  - `package.py` 重构：版本由发版链注入（平台文件不再声明 `CB_VERSION`/`CB_VERSION_CODE`），
    拆分 `--compile` / `--assemble` / `--check`，确定性 zip，生成 `manifest.json` 与 Release 正文；
    移除旧根目录 `build.sh`。
  - CI 改为只跑 `package.py --check`（PR/push 严格编译），不再在 tag push 上自动发布 Release；
    发布仅由维护者本地 `publish.sh` 执行。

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
