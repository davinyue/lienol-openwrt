# 修复 wifi-scripts 与 hostapd 版本错配导致 Wi-Fi 无法启动

## 背景

红米 AX6（`redmi,ax6-stock`）刷入当前分支编译的固件后，`ath11k`、Q6 无线固件和 NSS 双核固件均正常加载，但 Wi-Fi 无法启动。排查路由器日志发现 `hostapd` 和 `wpa_supplicant` 启动加载 ucode 入口脚本时报错：`Module /usr/share/hostap/common.uc does not export 'macaddr_keep'`，导致无法注册 `ubus` 服务，`netifd` 拉起 `radio0`/`radio1` 超时失败。

根因是提交 `560f27b451`（合并上游 `openwrt-25.12`）处理冲突时保留了新版 `netifd`（`2026-09-11`）和新版 `hostapd`（`2026-08-07~831364bf-r10`），却误将 `package/network/config/wifi-scripts/` 回退为旧版 `1.0-r2`，丢失了 `805dbe238b` 引入的 `wireless-macaddr.uc` 以及 `common.uc`、`wireless.uc`、`wdev.uc` 等配套实现。

## 目标

恢复与当前 `hostapd`、`netifd` 配套的 `wifi-scripts`（`1.0-r3`），编译 `.apk` 包并安装到红米 AX6，使 2.4G / 5G Wi-Fi 正常拉起且完整保留 NSS 驱动与无线硬件卸载能力。

## 范围

- 恢复 `package/network/config/wifi-scripts/` 至 `ddef2ff965` 版本（含上游 `openwrt-25.12` 的 3 个无线脚本修复）。
- 单独编译 `wifi-scripts` 生成 `.apk` 包。
- 通过 Netcatty SFTP 上传到红米 AX6 安装，并验证 `ubus`、`hostapd`、`wifi status`、`iw dev` 和 NSS offload 状态。

## 非目标

- 不修改任何 NSS 驱动、无线内核驱动（`mac80211`/`ath11k`）、固件包或 `hostapd`/`netifd` 源码。
- 不修改路由器 `/etc/config/wireless` 无线配置。
- 不执行 Git 提交或推送（除非用户另行要求）。

## 关键设计

- 使用 `git checkout ddef2ff965 -- package/network/config/wifi-scripts/` 完整恢复 `wifi-scripts` 17 个文件（版本升级为 `1.0-r3`，高于路由器当前的 `1.0-r2`）。
- 核对文件换行符均为 LF，并执行 `package/network/config/wifi-scripts/compile` 生成 `wifi-scripts-1.0-r3.apk`。
- 在路由器上使用 `apk add --allow-untrusted` 覆盖升级 `wifi-scripts`，随后安全重启 `wpad` 与无线管理进程，不破坏现有有线管理连接。

## 验收标准

- 本地成功编译 `wifi-scripts-1.0-r3.apk`，包内包含 `/usr/share/hostap/common.uc`（导出 `macaddr_keep` 等全部符号）及 `/lib/netifd/wireless-macaddr.uc`。
- 路由器安装 `wifi-scripts-1.0-r3` 后，`hostapd` 与 `wpa_supplicant` 无 ucode 语法错误，在 `ubus` 成功注册。
- `wifi status` 显示 `radio0`（5G）和 `radio1`（2.4G）均为 `"up": true`，`iw dev` 显示两个 AP 接口正常运行。
- NSS 驱动与 `ath11k` NSS offload 保持正常。

## 任务清单

### 分析

- [x] 通过 Netcatty 排查 AX6 日志并定位 `hostapd`/`wifi-scripts` 版本错配根因
- [x] 核实 `ddef2ff965` 的 `wifi-scripts` 已包含上游 25.12 修复且不影响 NSS 驱动

### 实施

- [x] 恢复 `package/network/config/wifi-scripts/` 至 `ddef2ff965`
- [x] 本地编译 `wifi-scripts` 生成 `1.0-r3` `.apk` 包
- [x] 上传 `.apk` 到红米 AX6 并完成安装与服务重启

### 验证

- [x] 验证路由器 `ubus`、`logread`、`wifi status`、`iw dev` 均正常启动
- [x] 验证 `dmesg` / `lsmod` 中 NSS 驱动及 `ath11k` NSS offload 状态正常

### 收尾

- [x] 更新当前进度与剩余风险
- [x] 确认全部验收完成后重命名需求记录为 `-done.md`

## 当前进度

已全部完成：
- 本地源码 `package/network/config/wifi-scripts/` 已恢复为 `ddef2ff965` 版本（`1.0-r3`），生成 `bin/packages/aarch64_cortex-a53/base/wifi-scripts-1.0-r3.apk`（SHA-256 `e62bdb8d1b12369fb777a8059266ae335a9cae628908abad4a65fd2c69d9b2b8`）。
- 已通过 Netcatty SFTP 上传至红米 AX6（`192.168.30.1`）并使用 `apk add --no-network --allow-untrusted` 从 `1.0-r2` 升级至 `1.0-r3`，清理临时安装包。
- 重启 `wpad` 与 `network`（`netifd`）后：`ubus` 成功注册 `hostapd`、`hostapd.phy0-ap0`、`hostapd.phy1-ap0`、`wpa_supplicant` 以及 `network.wireless` 的 `macaddr_get`/`macaddr_sync`/`macaddr_release`/`macaddr_list` 方法。
- `wifi status` 与 `iw dev` 确认 `radio0`（5G `phy0-ap0`，SSID `ylss_5g`，ch 48，80 MHz）和 `radio1`（2.4G `phy1-ap0`，SSID `ylss`，ch 5）均已 `up: true` / `AP-ENABLED`，已有终端通过 WPA3-SAE 完成连接与四次握手。
- NSS 驱动栈与 `ath11k` NSS offload 均保持完整生效：`nss_offload=1`，`/sys/kernel/debug/qca-nss-drv/stats/wifili` 显示 `wifili[0]_rx_deliverd = 1139`、`drops = 0`，`lan`/`wan`/`wan1` 均恢复 `up: true`。

## 风险与阻塞

- 当前修复仅在本地工作区生效，尚未提交到 Git 仓库；如需后续重新编固件并保留修复，可按需提交并推送。
- 路由器端 2.4G（`phy1-ap0`）因周围存在重叠 BSS 按 802.11 规范自动从 40 MHz 回落到 20 MHz，属正常行为。
