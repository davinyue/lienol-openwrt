# 同步 autocore 并修复 AX6 的 NSS 频率采集

## 背景

红米 AX6（`redmi,ax6-stock`）刷入固件后，LuCI 概览仍只显示 `CPU 使用率：CPU: 8%, NPU: 6%` 且缺少独立温度行。排查发现：
1. `.config` 中 `CONFIG_OVERRIDE_PKGS="autocore sms-tool"` 使 `feeds/lienol/other/lean/autocore`（来自 `lienol-openwrt-package`）覆盖了主仓库已更新的 `package/public/autocore`，导致实际打包的仍是旧版 `autocore-arm`。
2. 实机读取 `/proc/sys/dev/nss/clock/current_freq` 返回空并向 `dmesg` 刷屏 `Frequency Set to 1689600000`，根因是 `qca-nss-drv` 中 `nss_current_freq_handler()` 在读路径清零了 `*lenp`。而 `/sys/kernel/debug/clk/gcc_ubi0_core_clk/clk_rate`（即 `nss-core-clk`）可直接准确读取当前 NSS 频率且不刷屏。

## 目标

1. 同步主仓库 `package/public/autocore` 与 `lienol-openwrt-package/other/lean/autocore`（及本地 `feeds/lienol` 副本），保持两处完全一致。
2. 修复 `usage` 中 `nss_freq` 读取逻辑：优先读取 `/sys/kernel/debug/clk/gcc_ubi0_core_clk/clk_rate`，不存在时回退读取 `/proc/sys/dev/nss/clock/current_freq`。
3. 为 `package/qca/qca-nss-drv` 合入 `nss_current_freq_handler()` 读路径修复补丁并验证编译。
4. 编译新版 `autocore-arm` `.apk` 上传安装到红米 AX6，验证概览采集脚本与 LuCI 数据接口输出完整准确。

## 范围

- `lienol-openwrt/package/public/autocore/`
- `lienol-openwrt-package/other/lean/autocore/` 与 `lienol-openwrt/feeds/lienol/other/lean/autocore/`
- `lienol-openwrt/package/qca/qca-nss-drv/patches/`（及 `patches-11.4/` 若适用）
- 编译 `autocore-arm` 并通过 Netcatty 上传安装至红米 AX6（`192.168.30.1`）

## 非目标

- 不更改其他平台（x86、bcm27xx、rockchip 等）的 `autocore` 展示逻辑。
- 不修改路由器当前运行的内核模块（本次仅热部署 `autocore-arm`，`qca-nss-drv` 补丁在本地验证编译通过并供后续完整编固件生效）。
- 不执行 Git 提交或推送（除非用户另行要求）。

## 关键设计

- `usage` 中 IPQ807x 分支优先从 `/sys/kernel/debug/clk/gcc_ubi0_core_clk/clk_rate` 计算 `MHz`，为空时回退 `/proc/sys/dev/nss/clock/current_freq`，确保当前已刷机内核不刷屏 `dmesg` 且能实时拿到准确频率。
- 将主仓库 `autocore` 的 `Makefile`、`cpuinfo`、`tempinfo`、`usage` 完整同步至 `lienol-openwrt-package/other/lean/autocore/` 及 `feeds/lienol/other/lean/autocore/`。
- 在 `package/qca/qca-nss-drv/patches/0030-nss-drv-preserve-current-frequency-sysctl-reads.patch`（以及 `patches-11.4/` 同名编号补丁）修复 `nss_current_freq_handler()` 读路径清零 `*lenp` 与刷屏问题，递增 `PKG_RELEASE` 并编译验证。

## 验收标准

- `package/public/autocore`、`lienol-openwrt-package/other/lean/autocore`、`feeds/lienol/other/lean/autocore` 三处文件完全一致，`sh -n` 语法检查通过。
- `make package/qca/qca-nss-drv/{clean,compile}` 通过，补丁无 fuzz/报错。
- `make package/feeds/lienol/autocore/{clean,compile}` 生成新版 `autocore-arm` `.apk` 并成功安装到红米 AX6。
- 在红米 AX6 上实测 `/sbin/usage`、`/sbin/cpuinfo`、`/sbin/tempinfo` 以及通过 LuCI 对应 `ubus file exec` 调用均输出完整数据（含 `USR`、`SYS`、`NSS: load ... freq ... tcp ... udp ... other ... total ...`、CPU 频率、CPU/WiFi 温度），且 `dmesg` 不再新增 `Frequency Set to` 日志。

## 任务清单

### 分析

- [x] 定位 `feeds/lienol` 覆盖 `autocore` 原因
- [x] 定位 `qca-nss-drv` `current_freq` 读为空与刷屏根因并核实 `gcc_ubi0_core_clk` 时钟节点

### 实施

- [x] 优化 `usage` 的 NSS 频率读取并同步两处 `autocore` 及 `feeds/lienol` 副本
- [x] 为 `package/qca/qca-nss-drv` 新增 `current_freq` 读修复补丁
- [x] 编译验证 `qca-nss-drv` 与 `autocore-arm`
- [x] 通过 Netcatty 上传安装 `autocore-arm` 到红米 AX6

### 验证

- [x] 实机验证 `/sbin/usage`、`/sbin/cpuinfo`、`/sbin/tempinfo` 输出格式与数值
- [x] 确认重复执行 `/sbin/usage` 不再触发 `dmesg` 刷屏 `Frequency Set to`

### 收尾

- [x] 更新当前进度与风险
- [x] 全部验收完成后重命名需求记录为 `-done.md`

## 当前进度

已全部完成并实机验收通过：
- 优化 `package/public/autocore/files/arm/sbin/usage` 优先读取 `/sys/kernel/debug/clk/gcc_ubi0_core_clk/clk_rate`（缺失时回退 `/proc/sys/dev/nss/clock/current_freq`），并将 `Makefile` 的 `PKG_RELEASE` 显式调整为 `3`（避免浅克隆 `COMMITCOUNT=1` 导致版本号不递增）。
- 已完整同步至 `lienol-openwrt-package/other/lean/autocore/` 与 `lienol-openwrt/feeds/lienol/other/lean/autocore/`，三处 `diff -ru` 零差异、`sh -n` 通过。
- 新增 `package/qca/qca-nss-drv/patches/0030-nss-drv-preserve-current-frequency-sysctl-reads.patch` 并递增 `PKG_RELEASE` 至 `18`；`make package/qca/qca-nss-drv/{clean,compile}` 补丁 0 fuzz 应用并生成 `kmod-qca-nss-drv-6.12.122.12.5.2024.11.13~d5ee67b-r18.apk`。
- `make package/feeds/lienol/autocore/{clean,compile}` 生成 `bin/packages/aarch64_cortex-a53/lienol/autocore-arm-3.apk`（SHA-256 `3b627a7de67a38db047d7a80a844e89cf45506971dfe6d08e03d9e47f4f73840`），通过 Netcatty SFTP 上传至红米 AX6 完成 `Upgrading autocore-arm (1 -> 3)` 并清理临时包。
- 实机测试及 `ubus call file exec` 输出：
  - `/sbin/cpuinfo`：`ARMv8 Processor x 4 (1382.4MHz)`
  - `/sbin/tempinfo`：`CPU: 53.4°C WiFi: 58.0°C 50.0°C`
  - `/sbin/usage`：`USR: 0% SYS: 2% NSS: load 6% freq 1689.6MHz tcp 107 udp 23 other 0 total 130`
  - 重复执行 `/sbin/usage` 前后 `dmesg` 中 `Frequency Set to` 计数保持 `3 -> 3`，无新增刷屏。

## 风险与阻塞

- 当前改动（`lienol-openwrt` 与 `lienol-openwrt-package`、`feeds/lienol`）均留在本地工作区尚未提交推送。
- `qca-nss-drv` 的 `0030` 补丁已合入 12.5 默认版本目录 `patches/` 并通过编译验证；未改动 `patches-11.4/`（本地无 11.4 源码包未做 11.4 验证）。路由器上当前运行内核模块未热替换，该 sysctl 修复将在下次重编刷机后生效；现运行路由器通过读取 `gcc_ubi0_core_clk/clk_rate` 已完全正常。
