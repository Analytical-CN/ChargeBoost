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
| `CB_ID` | 否 | 模块 ID；不写时自动为 `charge_boost_<slug>`，必须全局唯一且小写 |
| `CB_REAPPLY_NOTE` | 否 | 拼进 README/service 注释的重写说明 |
| `CB_ONESHOT` | 否 | `1` = 一次性平台：`service.sh` 只执行一次 `chargeboostd --apply` 后退出，无常驻、无轮询（`service_oneshot.sh.in`）；默认 `0` 常驻 |
| `CB_RELOAD_NOTE` | 否 | 改配置后的生效提示，拼进 README，默认 `下次插拔` |

注释块：

- `/* CB_CONFIG_BEGIN ... CB_CONFIG_END */`：默认 `config.prop` 内容（至少 `ENABLE=1`）
- `/* CB_NOTES_BEGIN ... CB_NOTES_END */`：机型原理、实测数据、**风险声明**，会拼进模块 README

版本号**不写在平台文件里**：由发版链版本适配器 `adapters/version.py` 注入（module.prop 的
`version=v<releaseVersion>`，`versionCode = major*10000 + minor*100 + patch`）。

打包器自动生成（无需手写）：模块 ID `charge_boost_<slug>`、`module.prop` 的 `updateJson`、
`update_<id>.json`、产物清单 `dist/manifest.json`、Release 正文。

### 必须实现的钩子（`platform_api.h`）

- `init()`：校验节点存在/扫描；返回 `<0` 则守护退出
- `apply()`：充电开始时调用（及充电中 uevent / 周期重写）；`CB_ONESHOT 1` 平台在开机时调用一次；必须是幂等的
- `clear()`：拔电/退出时调用；不知道原值的节点可以只停写
- `reapply_ms()`：`0` = 纯事件驱动；`>0` = 充电中每 N ms 再调一次 `apply()`（厂商会重投票时需要）
- `config_kv(k, v)`：解析平台专属配置键；返回 1 表示已处理

### 约束与审查

- 只用 C 标准库 + `common.h` / `platform_api.h`，不要 `system()` / `popen()` / 执行 shell
- 文件在用户设备上以 **root** 运行并写 sysfs：PR 必须人工审代码，禁止写无关节点、禁止网络/后门/持久化改动
- CI（`.github/workflows/build.yml`）只做 `package.py --check`（静态元数据 + `-Werror` 编译全部平台）；**不再在 tag 上自动发布**
- README 的 `CB_NOTES` 必须写清楚风险声明

## 发版与上传（维护者）

按《发版与上传链条规范》双通道执行，本仓库只放工程侧差异（`scripts/`、`chains/`、`adapters/`、`lib/`、`config/`）；
框架公共库（runner/registry/contract/state/adapter/bootstrap）由框架提供，**不得复制进本仓库**。

### 前置

- 框架 runner：默认 `$HOME/Data/FrameWork/发版链规范及其框架runner`，或环境变量 `CB_FRAMEWORK` 指到该目录
- 交叉编译器：`ANDROID_NDK_HOME` 或 `CB_NDK`（本机可写进 `config/chain.local.conf`，已 gitignore）
- GitHub 凭据：`GH_TOKEN`（或 `GITHUB_TOKEN`），或 `config/chain.local.conf` 里 `CB_GH_TOKEN_FILE` 指向 token 文件
- 真机部署（可选）：`config/chain.local.conf` 的 `CB_DEPLOY_TARGETS=tag=serial,...`（如 `y700gen4=HA2A00BA,honor_gtpro=100.98.76.77:5555`）；留空则 dev 链跳过设备部署，verify 仍校验产物完整性

### 版本管理（`adapters/version.py`）

- dev 版本：`<baseline>-dev.<seq>`，由 `version-state/dev` 游标递增（只消耗 dev 序号）
- release 版本：`<baseline>`（`rel_seq` 递增 1 时 patch+1），从 `version-state/release` 计算
- 游标文件在 `version-state/`，属框架运行时状态（gitignore），首次在新机器使用需按当前待发基线初始化：
  `{"baseline":"1.1.0","dev_seq":0,"rel_seq":0}`（缺省时适配器回落 `config/chain.conf` 的 `CB_BASELINE`）
- **每次成功发布后**把两个 `version-state/*` 的 `baseline` 改成下一版本号并归零 `dev_seq`/`rel_seq`
  （同时改 `config/chain.conf` 的 `CB_BASELINE`），保持 dev 产物 `releaseVersion` 与下次 release 版本一致
- 规范要求的基线标记/提升在框架 0.1.0 骨架中未实现：工程用 `dist/dev-verified.json` 作为 dev 验证记录，
  `verify-provenance` 强制校验「产物哈希 == 验证记录 + HEAD == 验证提交」；若 publish 链中途失败，
  框架已推进游标，需把 `version-state/release` 的 `rel_seq` 恢复到失败前值（通常归零）再重试同版本

### 两条链

**dev（发版链，内部测试，不公开）：`./release.sh`**

行为顺序（`chains/dev.chain`）：

| 行为 | 职责 | 回滚 |
|---|---|---|
| `resolve-version` | 取适配器注入的版本/通道 | — |
| `fingerprint` | 源码+工具链指纹，判定哪些平台需重编，写 `dist/fingerprint.json` | — |
| `build` | 只编译需重编平台 → `dist/bin/<tag>/chargeboostd` | — |
| `package` | 组装模块目录、zip、`update_<id>.json`、`manifest.json`、`release-notes.md` | — |
| `commit` | 仅本地提交源码改动（不推远端），记录提交前后 HEAD | `rollback-commit` |
| `deploy` | 部署到 `CB_DEPLOY_TARGETS` 设备（备份原模块；串行、确定） | `rollback-deploy` |
| `verify` | 独立验证产物（zip/module.prop/update json/ELF/设备哈希/守护进程）并写 `dist/dev-verified.json` | — |

- stdout 仅一行 JSON：`{"ok":true,"channel":"dev","version":"1.1.0-dev.1","tag":"dev-v1.1.0-dev.1","commit":"…","ms":…}`
- 成功后框架只打**本地** tag `dev-v<version>`；失败自动逆序回滚（先失败行为自身清理，再逆序已成功行为）

**release（上传链，对外公开）：`./publish.sh`**

行为顺序（`chains/release.chain`）：

| 行为 | 职责 | 回滚 |
|---|---|---|
| `resolve-version` | 取 release 版本 | — |
| `verify-authorization` | 静默校验预配置 token 有仓库 push 权限 | — |
| `verify-provenance` | 哈希/HEAD 必须与 `dev-verified.json` 一致，无记录拒绝（先于一切副作用） | — |
| `git-sync` | 仅推送源码分支 `CB_BRANCH`（不推 tag），要求工作区干净 | `rollback-git-sync`（保留远端提交） |
| `release-upsert` | 建/更新草稿 Release（`draft=true`，不上传前不公开） | `rollback-release-upsert`（删草稿） |
| `assets-upload` | 上传 manifest 全部资产（同名先删后传） | `rollback-assets-upload`（删已传资产） |
| `verify-assets` | 下载远端资产逐项比对 sha256/大小，写 `dist/assets-verified.json` | 失败触发逆序回滚 |
| `publish` | 取消草稿发布（不可逆；已发布即成功） | `rollback-release-upsert`（仅删草稿） |

- release 链**不重新构建**，只提升 dev 验证过的产物；成功后框架打 `v<version>` tag 并推送
- 失败自动回滚：删已传资产、删草稿（不删已发布），部分失败标 `"rollback":"partial"`
- 退出码：0 成功；10–19 前置条件/校验失败（无副作用）；20–29 环境/依赖；30–39 设备/远端；40–49 部分成功；50+ 框架内部

### 本地自测

```sh
./chain check                                  # 注册期合规检查
python3 package.py --check                     # CI 同款：静态检查 + -Werror 编译全部平台
./release.sh                                   # 完整 dev 链（建议先在仓库副本跑）
./release.sh --verbose                         # 调试用：日志透传 stderr
./chain status                                 # 查看游标/上次结果/待补做动作
```

装到设备后（模块目录名 = 模块 ID）：
```sh
adb push dist/charge_boost_for_<slug>.zip /data/local/tmp/   # 或直接 KSU/Magisk 安装 zip
# 日志: dmesg | grep chargeboost
```

> 同一版本号一个统一 Release，挂全部机型 zip + `update_<id>.json`；各机型 `updateJson` 只指向自己的 JSON，
> 更新器不会串包。模块 ID 变更/重命名（如早期 `charge_boost` → `charge_boost_<slug>`）属于**新模块**，
> 须在 Release 说明与 README 提示用户先卸载旧模块。
