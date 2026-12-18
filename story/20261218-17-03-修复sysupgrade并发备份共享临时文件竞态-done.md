# 修复 sysupgrade 并发备份共享临时文件竞态

## 背景

在红米 AX6 上通过 LuCI「系统 → 备份与更新 → 生成备份」（`/cgi-bin/cgi-backup`）导出配置备份时，当两次 `sysupgrade` 备份/列表请求并发重叠（例如误双击按钮、浏览器下载插件二次请求或与 `--list-backup` 并行），会产出仅 198 字节的损坏 `.tar.gz`（仅含 `10_disable_services` 且末尾混入明文 `Failed to create the configuration backup.`）。

排查确认根因在 `package/base-files/files/sbin/sysupgrade`：
1. 第 37 行写死共享路径 `export CONFFILES=/tmp/sysupgrade.conffiles`，并发进程互相截断或删除该文件导致 `tar -T "$CONFFILES"` 写入 0 字节并失败；
2. 第 328 行错误提示未重定向至 `>&2`，通过 `stdout` 混入了 `cgi-backup` 输出的 gzip 流。

## 目标

1. 修复源码中 `sysupgrade` 的并发临时文件竞态与错误流污染问题；
2. 同步更新红米 AX6 路由器上的 `/sbin/sysupgrade`，验证并发 `cgi-backup` 均产出完整有效备份。

## 范围

- `package/base-files/files/sbin/sysupgrade`
- 路由器端 `/sbin/sysupgrade` 热更新与并发回归验证

## 非目标

- 不修改 `lib/upgrade/stage2` 的刷机二阶段逻辑；
- 不修改 LuCI 前端页面；
- 不替用户导出最终备份文件。

## 关键设计

- 将 `CONFFILES` 改为 `/tmp/sysupgrade.conffiles.$$`，同时使 `build_list_of_backup_overlay_files` 派生的 `.packagesfiles` / `.conffiles` / `.keepfiles` 自然按 PID 隔离；
- 增加 `trap` 在 `EXIT INT TERM` 时清理本次进程的 `$CONFFILES` 及派生临时文件；
- 将 `Failed to create the configuration backup.` 重定向至 `>&2`。

## 验收标准

- `sh -n package/base-files/files/sbin/sysupgrade` 与 `git diff --check` 通过；
- 红米 AX6 上 `/sbin/sysupgrade` 与源码校验和一致；
- 红米 AX6 上间隔 1 秒并发发起两次 `/cgi-bin/cgi-backup` 请求，两份输出均完整通过 `gzip -t` 与 `tar -tzf` 校验，且 `/tmp` 无残留 `sysupgrade.conffiles*`。

## 任务清单

### 分析

- [x] 定位 198 字节损坏备份根因并复现并发竞态
- [x] 核对全仓库 `CONFFILES` 与 `trap` 使用范围，确认无副作用

### 实施

- [x] 修改 `package/base-files/files/sbin/sysupgrade`
- [x] 同步更新红米 AX6 路由器 `/sbin/sysupgrade`

### 验证

- [x] 本地执行语法与 diff 检查
- [x] 在 AX6 上执行并发 `cgi-backup` 回归验证并清理测试产物

### 收尾

- [x] 更新进度并标记需求文件为 `-done`

## 当前进度

已完成源码修复、红米 AX6 `/sbin/sysupgrade` 热更新与并发回归验证：
- 本地 `sh -n`、`git diff --check` 通过，SHA-256 为 `62aaa82c9cbfc5ecfc87845af622d63bde5246601f0b63b765a1f33fc148f90a`；
- 红米 AX6 上 `/sbin/sysupgrade` 替换完成且 SHA-256 一致；
- 间隔 1 秒并发发起两次 `/cgi-bin/cgi-backup` 并叠加一次 `sysupgrade -l`，两份输出均为 43,631 字节、`gzip -t` 与 `tar -tzf`（78 项，含 `usr/bin/update-op-hosts.sh`）通过，`/tmp/sysupgrade.conffiles*` 无残留，临时测试文件已删除。

## 风险与阻塞

无。
