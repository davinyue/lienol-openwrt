# 调整红米 AX6 的 NSS 内存配置默认值为 MEDIUM

## 背景

红米 AX6（512MB RAM）对应的 `redmi_ax6` 与 `redmi_ax6-stock` 属于 `qualcommax/ipq807x` 子目标，当前 `package/qca/qca-nss-drv/Config.in` 对所有 `TARGET_qualcommax_ipq807x` 默认选中 `CONFIG_NSS_MEM_PROFILE_HIGH=y`（1GB+ 配置），新建 AX6 配置时不会默认选择匹配 512MB 内存的 `CONFIG_NSS_MEM_PROFILE_MEDIUM=y`。

## 目标

修改 `package/qca/qca-nss-drv/Config.in`，使红米 AX6（`redmi_ax6` 与 `redmi_ax6-stock`）默认选中 `CONFIG_NSS_MEM_PROFILE_MEDIUM=y`，且不影响其他 IPQ807x 设备的默认值与手动覆盖能力。

## 范围

- `package/qca/qca-nss-drv/Config.in`

## 非目标

- 不改动现有 `.config` 文件。
- 不改变其他 IPQ807x / IPQ60xx / IPQ50xx 设备的默认内存档位。
- 不重新编译固件或驱动模块。

## 关键设计

在 `package/qca/qca-nss-drv/Config.in` 的 `Memory Profile` choice 中，在 `default NSS_MEM_PROFILE_HIGH if TARGET_qualcommax_ipq807x` 之前增加：
`default NSS_MEM_PROFILE_MEDIUM if (TARGET_qualcommax_ipq807x_DEVICE_redmi_ax6 || TARGET_qualcommax_ipq807x_DEVICE_redmi_ax6-stock)`

## 验收标准

- 使用临时 Kconfig 验证：`redmi_ax6` 和 `redmi_ax6-stock` 新配置均默认生成 `CONFIG_NSS_MEM_PROFILE_MEDIUM=y`。
- `redmi_ax6-stock` 显式配置 `CONFIG_NSS_MEM_PROFILE_HIGH=y` 时仍可手动覆盖生效。
- 其他 IPQ807x 1GB 设备（如 `xiaomi_ax9000`）新配置仍默认生成 `CONFIG_NSS_MEM_PROFILE_HIGH=y`。
- 正式 `.config` 未被修改。

## 任务清单

### 分析

- [x] 定位 `NSS_MEM_PROFILE` 定义位置与 Kconfig choice 求值顺序
- [x] 核实 `redmi_ax6` 与 `redmi_ax6-stock` 的精确 Kconfig 符号名

### 实施

- [x] 修改 `package/qca/qca-nss-drv/Config.in`

### 验证

- [x] 通过临时配置执行 Kconfig 解析验证 4 个场景，并确认正式 `.config` 未变动

### 收尾

- [x] 更新进度并在全部验收完成后重命名需求记录为 `-done.md`

## 当前进度

已完成并全部验收通过：
- 在 `package/qca/qca-nss-drv/Config.in` 的 `Memory Profile` choice 中新增 `default NSS_MEM_PROFILE_MEDIUM if (TARGET_qualcommax_ipq807x_DEVICE_redmi_ax6 || TARGET_qualcommax_ipq807x_DEVICE_redmi_ax6-stock)`（置于 `TARGET_qualcommax_ipq807x` 通用默认值之前）。
- 使用临时配置运行 `./scripts/config/conf --defconfig` 验证全部 4 个场景：
  - `redmi_ax6`：默认 `CONFIG_NSS_MEM_PROFILE_MEDIUM=y`
  - `redmi_ax6-stock`：默认 `CONFIG_NSS_MEM_PROFILE_MEDIUM=y`
  - `redmi_ax6-stock` 显式选 `HIGH`：保留 `CONFIG_NSS_MEM_PROFILE_HIGH=y`
  - `xiaomi_ax9000`：仍默认 `CONFIG_NSS_MEM_PROFILE_HIGH=y`
- 验证前后正式 `.config` SHA-256 完全一致，`git diff --check` 无告警。

## 风险与阻塞

- 改动目前在本地工作区未提交；已有 `.config` 不会因 Kconfig 默认值变更被自动覆盖（现有正式 `.config` 本身已是 `CONFIG_NSS_MEM_PROFILE_MEDIUM=y`）。
