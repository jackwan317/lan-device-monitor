# 局域网设备掉线监控

用于持续检测核心交换机、汇聚交换机和视频会议终端。连续失败达到阈值后，通过飞书群机器人和 SMTP 邮件告警；恢复后发送恢复通知。支持核心故障抑制、父子设备关联、批量异常合并、SQLite 持久化和日志轮转。

## 系统兼容性

- Windows 7 SP1：使用 64 位 Python 3.8.10 打包；系统需安装 SHA-2 更新（通常为 KB4474419）和 Microsoft Visual C++ 2015–2022 Redistributable。
- Windows 10：支持 64 位系统。
- 默认调用系统自带 `ping.exe`，普通用户即可运行，无需原始 ICMP 管理员权限。
- 32 位 Windows 必须在 32 位 Python 3.8.10 环境重新打包，64 位程序无法运行。

程序本身不依赖已安装的 Python；`dist\lan-device-monitor.exe` 为打包后的独立程序。

## 配置

1. 将 `config\config.example.yaml` 复制为 `config\config.yaml`。
2. 修改核心交换机、每组汇聚交换机和终端的名称及 IP。
3. 修改 SMTP 地址、端口、发件人和收件人。
4. 在 Windows“系统属性 → 高级 → 环境变量”中新增：
   `FEISHU_WEBHOOK`、`FEISHU_SECRET`、`SMTP_USERNAME`、`SMTP_PASSWORD`。
5. 真实密钥不得写入 YAML、批处理文件或日志。

若只需要一个通知渠道，可从 `enabled_channels` 删除另一个渠道，并删除对应配置。静态维护时，将监控组的 `maintenance` 改为 `true`；程序继续 Ping 和记录，但不创建该组告警。

## 首次验证

在项目目录打开命令提示符：

```bat
dist\lan-device-monitor.exe validate-config --config config\config.yaml
dist\lan-device-monitor.exe check-once --config config\config.yaml
dist\lan-device-monitor.exe test-notification --channel feishu --config config\config.yaml
dist\lan-device-monitor.exe test-notification --channel email --config config\config.yaml
```

前台试运行：

```bat
dist\lan-device-monitor.exe run --config config\config.yaml
```

查看持久化状态：

```bat
dist\lan-device-monitor.exe status --config config\config.yaml
```

## 打包与开机运行

必须在目标位数一致的 Windows 上打包。Win7 请安装 Python 3.8.10；随后双击 `build-windows.bat`。脚本会创建隔离环境、安装锁定依赖、执行测试并生成 `dist\lan-device-monitor.exe`。

确认前台运行正常后，以管理员身份运行 `install-startup-task.bat`。它会创建名为 `LanDeviceMonitor` 的开机计划任务，并以 SYSTEM 身份运行。飞书和 SMTP 凭据必须设置为“系统变量”，仅设置为当前用户变量时 SYSTEM 无法读取。

卸载开机任务：以管理员身份运行 `uninstall-startup-task.bat`。数据库和日志不会被删除。

## 数据和日志

- SQLite：`data\monitor.db`
- 日志：`logs\monitor.log`
- 原始 Ping 历史默认保留 30 天，事件默认保留 365 天。
- 程序重启会恢复设备状态和未关闭事件，不会重新发送首次故障告警。

## 开发测试

```bat
py -3.8 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python -m pytest
```

测试使用模拟探测和通知，不会 Ping 生产地址，也不会发送真实消息。
