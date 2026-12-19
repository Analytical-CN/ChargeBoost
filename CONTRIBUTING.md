# 贡献指南

## 添加新机型

只需在 `platforms/` 放一个 `for_<slug>.c`（复制 `templates/for_example.c`），
**不要改 `src/` 和 `package.py`**。打包器会自动发现并构建它。

### 工作文件契约

顶部 `#define`（打包器用正则读取，务必独立成行）：

| 宏 | 必填 | 说明 |
|---|---|---|
| `CB_NAME` | 是 | 模块显示名，如 `Charge Boost for honorGTpro` |
| `CB_MODEL` | 是 | 中文机型名，如 `荣耀 GT Pro (PPG-AN00)` |
| `CB_MATCH` | 是 | `ro.product.model` 匹配串，多个用逗号分隔；用于生成 `customize.sh` 校验 |
| `CB_DESCRIPTION` | 是 | 模块管理器描述 |
| `CB_VERSION` / `CB_VERSION_CODE` | 否 | 默认 `v1.0` / `1` |
| `CB_REAPPLY_NOTE` | 否 | 拼进 README/service 注释的重写说明 |

注释块：

- `/* CB_CONFIG_BEGIN ... CB_CONFIG_END */`：默认 `config.prop` 内容（至少 `ENABLE=1`）
- `/* CB_NOTES_BEGIN ... CB_NOTES_END */`：机型原理、实测数据、**风险声明**，会拼进模块 README

### 必须实现的钩子（`platform_api.h`）

- `init()`：校验节点存在/扫描；返回 `<0` 则守护退出
- `apply()`：充电开始时调用（及充电中 uevent / 周期重写）；必须是幂等的
- `clear()`：拔电/退出时调用；不知道原值的节点可以只停写
- `reapply_ms()`：`0` = 纯事件驱动；`>0` = 充电中每 N ms 再调一次 `apply()`（厂商会重投票时需要）
- `config_kv(k, v)`：解析平台专属配置键；返回 1 表示已处理

### 约束与审查

- 只用 C 标准库 + `common.h` / `platform_api.h`，不要 `system()` / `popen()` / 执行 shell
- 文件在用户设备上以 **root** 运行并写 sysfs：PR 必须人工审代码，禁止写无关节点、禁止网络/后门/持久化改动
- CI（`.github/workflows/build.yml`）会用 `-Werror` 编译全部平台并上传产物；打 tag 时自动发 Release
- README 的 `CB_NOTES` 必须写清楚风险声明

### 发布（维护者）

发版时：更新各平台 `CB_VERSION`/`CB_VERSION_CODE` → 更新 `CHANGELOG.md` → 为每个机型写 `update/<tag>.json`（version/versionCode/zipUrl/changelog）→ 打 tag 推送，CI 自动构建并发布 Release。

### 本地自测

```sh
CB_NDK=/path/to/ndk-aarch64 CB_STRICT=1 ./build.sh <slug>
# 产物: dist/charge_boost_for_<slug>.zip
```
装到设备后：
```sh
adb push dist/charge_boost_for_<slug>/chargeboostd /data/adb/modules/charge_boost/
# 或直接 KSU/Magisk 安装 zip；日志: dmesg | grep chargeboost
```
