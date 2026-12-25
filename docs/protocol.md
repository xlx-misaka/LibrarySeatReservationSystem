# 图书馆座位预约与刷卡签到系统接口文档

系统管理座位 1。A 板只负责识别刷卡与回执，B 板只负责采样和显示，所有登记决策在后端执行。下文的“读者 A/B”表示两张卡，与两块开发板的名称无关。

## 1. 接线与固件

两块均为 ESP32-C3-DevKitM-1-N4X，Arduino 框架，PlatformIO 板型 esp32-c3-devkitm-1，对应 ESP32C3 Dev Module，USB CDC On Boot 为 Disabled。使用板载 USB 转串口，115200 波特。板载 WS2812 位于 GPIO8，GRB 排列。

|A 板|RC522 / S50|说明|
|---|---|---|
|3V3、GND|3.3V、GND|共地，RC522 使用 3.3V|
|GPIO4|SCK|SPI 时钟|
|GPIO5|MISO|从机输出|
|GPIO6|MOSI|主机输出|
|GPIO7|SDA / SS|SPI 片选|
|GPIO10|RST|复位，IRQ 悬空|
|GPIO8|板载 RGB|无需外接|

|B 板|HC-SR04|说明|
|---|---|---|
|5V、GND|VCC、GND|共地|
|GPIO4|Trig|10 微秒高电平|
|GPIO5|Echo|Echo 经 1 kΩ 到 GPIO5 节点，该节点经 2 kΩ 到 GND，沿用已做分压，勿将 Echo 直接接 GPIO|
|GPIO8|板载 RGB|无需外接|

在根目录执行。两个 config.h 只保存在本机，未复制时使用示例占位配置，可以编译，无法连接实际网络。

```bash
source .venv/bin/activate
uv pip install platformio
cp firmware/board_a_rfid/config.example.h firmware/board_a_rfid/config.h
cp firmware/board_b_seat/config.example.h firmware/board_b_seat/config.h
# 编辑两份 config.h，再编译
pio run
# 分别接入对应开发板，用实际串口替换示例路径
pio run -e test_a -t upload --upload-port /dev/ttyUSB0
pio device monitor -p /dev/ttyUSB0 -b 115200
# 退出串口监视器后再上传
pio run -e test_b -t upload --upload-port /dev/ttyUSB1
pio run -e a -t upload --upload-port /dev/ttyUSB0
pio run -e b -t upload --upload-port /dev/ttyUSB1
```

可选独立灯控排查环境为 `test_rgb`。上传后暂停读卡，GPIO8 每秒切换红、绿、蓝、熄灭，交替测试两种 24 位时序及 32 位帧。串口 match 为引脚回读与目标数据吻合的次数，需同时目视验证灯珠。完成后用 `test_a` 恢复读卡自检。

自检程序不依赖网络。test_a 启动时先保持 RC522 复位，依次显示红、蓝。启用读卡器后打印版本，依次显示黄、绿，再熄灭。每步约 1.5 秒，等约 8 秒后贴卡，绿灯亮 2 秒并打印一次 UID，持续贴卡不重复。GPIO8 使用 RMT 发送 GRB 数据，四种颜色和熄灭均使用相同时序，零位和一位的高电平分别为 300 ns 和 700 ns。test_a 使用 400 kHz 与 4 MHz 核对版本，通信异常时反复红蓝交替并重试，串口显示 MISO 上下拉读值。test_b 每秒打印距离，近红远绿，无回波紫灯。主程序 A 填入 Wi-Fi 与 Broker 局域网地址，B 填入 Wi-Fi，连接后串口打印 B 的 IP。建议固定 DHCP 租约。B 板门限与服务端同步修改。

### A 板刷卡无响应时

正式固件使用 1 MHz SPI，每 3 秒输出一组串口状态。用 115200 波特率查看 A 板串口。测试前先移开所有卡片，等到 MQTT 已连接，再将一张卡贴近天线 1 秒，移开 2 秒后重复。每次贴卡会触发真实业务操作。

| 串口现象 | 含义与下一步 |
| --- | --- |
| `version=92`、`scans` 增长，空闲时 `timeout` 接近扫描次数 | 当前 RC522 能响应，空闲无卡时出现计时器超时正常 |
| 贴卡后 `select` 增加、`held=1` | 读到了卡。持续贴卡只上报一次，移开后应出现 `RFID removed, ready` |
| 反复 `RFID reset, ready=0` 或版本为 00、FF | 读卡器自检未通过。断电后检查 3.3 V、共地、RST 和 SPI 接线 |
| 打印卡号后持续 `pending=1` | 等待后台回执。检查 `wifi=1`、`mqtt=0` 和服务端事件记录 |
| 有“签到”“签退”或拒绝原因，但灯无变化 | 回执已到。观察 GPIO8 的灯和 `RGB readback failed` 日志 |

主程序只在读卡器异常或连续 5 次读卡通信失败时尝试重置 RC522，间隔至少 2 秒。重置期间保留已贴卡标记，健康状态下连续 3 次无卡后才允许下一次刷卡。上电时若卡已经贴在天线上，设备可能立即读卡。

## 2. MQTT

测试使用 TCP 1883，非保留消息，UTF-8 JSON。演示协议不带认证和加密，仅在隔离的实验网络中使用。A 通过 PubSubClient 以 QoS 0 发送，服务端以 QoS 1 订阅和发布回执，A 以 QoS 1 订阅回执。A 在应用层每 2 秒重试同一笔未确认报文，收到匹配的 event_id 即停止。网络重投不生成第二次刷卡。

**A → 后台**　`seats/1/swipe`

```json
{"event_id":"reader-01-339e-17","seat_id":1,"card_uid":"04A1B2C3","ts":12504}
```

UID 为大写十六进制，字节补零，不带空格。ts 为设备本地毫秒计数，仅供诊断，事务时间取后台 Unix 秒。主程序用 MAC、随机数和毫秒计数生成 event_id，每 100 ms 用 WUPA 检查在场，HALT 后仍探测。连续三次无应答才接受下一次贴卡。仅允许一笔在途，等待确认期间新贴卡会红闪，需移开再刷。断电不保存在途消息。

**后台 → A**　`seats/1/ack`

```json
{"event_id":"reader-01-339e-17","seat_id":1,"ok":true,"reason":"签到","state":"ACTIVE","color":"green"}
```

|reason|ok|A 板约 450 ms 短闪|
|---|---|---|
|签到|true|green 绿|
|签退|true|blue 蓝，座位能否开放另看 B 板|
|争用、待核实|false|red 红|

同一 event_id 始终返回已存回执，state 为首次处理后的状态。格式错误的报文只写后台诊断日志。只有首次有效处理计入事件查询和统计。

## 3. CoAP

B 监听 UDP 5683。单段资源路径，短报文，JSON Content-Format 50，支持 CON 与 NON、最长 8 字节 Token。后台约每秒 GET 一次，单次请求等待 0.75 秒。固件只实现本项目使用的 CoAP 子集，不依赖分块、Observe 或 DTLS。

**GET /seat** 返回 2.05 Content。

```json
{"seat_id":1,"distance_cm":27.4,"occupied":true,"valid":true,"indicator":"red","uptime_ms":42100}
```

B 每秒测距一次，30 ms 无回波返回 distance_cm=null、valid=false、occupied=false。occupied 为板端瞬时判断，后台以 distance_cm ≤ DISTANCE_CM 计算并去抖。uptime_ms 固定为本次测距开始时的开机毫秒数，同一值不会重复计数。回绕、重启、离线重连或采样间隔过长后重新累计。无效读数不改变物理判定，不作为释放依据。

**PUT /indicator** 的请求和 2.04 Changed 响应分别如下。

```json
{"mode":"yellow_blink"}
```

```json
{"indicator":"yellow_blink"}
```

mode 可取下表四个灯色。非法模式返回 4.00，未知路径返回 4.04。回读值表示固件已执行的模式，黄闪每 500 ms 翻转。回读无法判断灯珠本身是否损坏。重连先 GET，再强制 PUT 正确模式，即便 GET 显示相同颜色也同步一次。PUT 失败时页面显示未知，随后按 GET 回读校正。固件在 Wi-Fi 断开或连续 4 秒未被轮询时自行转紫。

## 4. 业务状态机

|当前状态|条件|下一状态|B 板模式|
|---|---|---|---|
|VERIFY 待核实|在线且确认空置，无有效登记或到期待办|FREE 可登记或 RESERVED 等预约人|green|
|FREE|预约开始，签到窗口未结束|RESERVED|green|
|FREE / RESERVED|无冲突现场刷卡 / 预约人刷卡，在线且空置|ACTIVE 已登记|red|
|RESERVED|他人刷卡|拒绝，保持 RESERVED|green|
|ACTIVE / AWAY|他人刷卡|记录争用并保持登记|原模式|
|ACTIVE|签到后已确认坐下，随后确认空置|AWAY 暂离保留|yellow_blink|
|AWAY|到期前重新确认占用|ACTIVE，清除暂离计时|red|
|有登记|本人移卡重刷，立即结束登记|已确认空置才开放，否则 VERIFY|green / purple_verify|
|RESERVED / ACTIVE / AWAY|签到、使用或暂离到期|在线确认空置才释放，否则保留原记录进入 VERIFY|green / purple_verify|
|FREE / RESERVED|确认现场有物体且无登记|VERIFY，拒绝新登记|purple_verify|
|任意|失联或数据陈旧|禁止新签到与自动释放，保留登记和计时|页面提示，实际灯色未知|

- 默认先有 3 个不同周期的有效一致读数，才建立或切换物理状态。无效样本跳过。已经确认空置时遇到新的近距离候选，也会暂缓释放。服务刚启动时先视作离线，禁止用上次运行的旧读数放行。
- 预约按 [start,end) 判断重叠，首尾相接允许。签到窗口为 [start,min(start+30,end))。预约签到后使用截止为预约结束；现场登记默认 120 秒，最迟到下一预约开始。首次坐下前保持红灯，避免刚刷卡就误报暂离。提前签退终止该次预约占用。
- 现场占用与有效登记相互独立。主动签退立即写入结束时间，椅上仍有物体时锁定。自动到期则保留登记直到在线确认空置。暂离截止与使用截止取较早者。离线期间时钟继续运行，到期后挂起释放，重连不能直接用断网前的空置结论。若下一预约已开始，释放后绿灯只对预约人开放。
- GET 首次失败立即暂停自动释放，连续失败达到阈值才标记离线。重连后等新样本完成去抖。灯色同步不改变数据库登记结果。

## 5. HTTP 与存储

[网页预览模式](../README.md#只看网页和-api)仅加载 Flask 路由和预览数据库，使用 5001 端口。下文描述设备模式。

直接运行 `server/app.py` 时，Flask 绑定 127.0.0.1:5000，单进程启动一个 MQTT 客户端和一个轮询线程。浏览器每秒刷新，POST 使用 application/json，时间为 Unix 秒。输入或冲突错误返回 HTTP 400 和 error 字段。

|路由|输入|成功响应|
|---|---|---|
|GET /|无|控制台 HTML|
|GET /api/status|无|state、online、fresh、physical、reading、desired、actual、session、expires、reservations、now、checkin、a、b 等|
|POST /api/cards|{"a":"A001","b":"B002"}|200，ok=true。两张卡须不同，2–20 位十六进制，仅配置快捷选择，不限制现场卡|
|POST /api/reservations|{"card_uid":"A001","start":1800000000,"end":1800000120}|201，ok=true。替换为实际预约时间|
|GET /api/events?q=争用|q 可省略，按原因、卡号或事件 ID 模糊匹配|最新 100 条倒序事件数组|

physical 为 null、0、1，分别代表尚未确认、空置、占用。expires 为当前登记的最早截止时间，剩余秒数取 max(0,expires-now)。desired 为目标模式，actual 为最近回读。完整建表语句见 [schema.sql](../server/schema.sql)。

|表|关键列与含义|
|---|---|
|reservations|id、seat_id、card_uid、start、end、status。pending 待签到，used 已使用，expired 未签到超时|
|sessions|id、seat_id、card_uid、reservation_id、start、deadline、seated、away_since、end、reason。end IS NULL 表示有效登记|
|seat_readings|id、seat_id、ts、distance_cm、valid、occupied、online、uptime_ms、indicator。occupied 保存去抖判定|
|events|id、seat_id、ts、old_state、new_state、reason、event_id、card_uid、ack。内部事件允许 event_id 为空，刷卡回执为 JSON 文本|
|seat|单行运行状态，保存连接、新鲜度、去抖候选及次数、灯色、演示卡映射|

SQLite 启用 WAL。BEGIN IMMEDIATE 将预约冲突检查与插入、刷卡查重与状态变更串行化。sessions 的部分唯一索引兜底限制每座最多一条有效登记。events.event_id 唯一，回执与业务一同提交后再发布。

## 6. 联调与验收

[README](../README.md) 给出无硬件运行命令。模拟器内置 Broker 只监听回环，已有服务时用 `python scripts/simulate_devices.py --broker 127.0.0.1`。真机使用可被 A 板访问的局域网 Broker，停用模拟器，启动两块板后执行下列示例。地址需替换为实际值。

```bash
source .venv/bin/activate
mkdir -p data
MQTT_HOST=192.168.1.100 MQTT_PORT=1883 COAP_URL=coap://192.168.1.101:5683 \
SEAT_DB=data/run01.sqlite CHECKIN_SECONDS=30 AWAY_SECONDS=20 USE_SECONDS=120 \
DISTANCE_CM=50 DEBOUNCE=3 OFFLINE_FAILURES=3 FRESH_SECONDS=3 python server/app.py
```

1. 等待控制台显示 B 在线、空置和绿灯。真机用自检串口读到的 UID 配置卡 A/B。开始时间留空，预约 A，30 秒内刷 A 再刷 B。仅 A 登记，B 收到争用红闪，座位仍红。
2. 模拟器分别输入 sit、empty、sit，每步等待至少三次有效采样。观察红、黄闪倒计时、红。坐着再刷 a 应蓝闪签退，座位紫灯，输入 empty 确认后才转绿。另开一轮坐下后离开超过 20 秒检查自动释放。invalid 模拟无回波。
3. 新一轮刷 a 后立即 retry，检查同一回执且无第二次签到。坐下再离开，黄闪后 off，等到暂离超时仍保留登记。输入 on，检查 GET 回读、PUT 同步与三次空置后释放。真机可断开 B 的网络后恢复。
4. 按 [Spark 实验指南](../spark/run_standalone_guide.md) 验证 09:20–09:45、两项占用率、聚类和分类报告。模拟数据与真机数据使用不同数据库，导出虚拟数据时加 --virtual。

## 7. 本机 Windows 热点联调

本机为 Windows 11 + WSL2，服务在 Windows 用户环境运行，避免 WSL 的 VPN 路由影响热点。先给两板供电，电脑保持上游网络连接。在 WSL 项目根目录按需运行以下命令。

```bash
bash scripts/windows_lab.sh status
bash scripts/windows_lab.sh start
bash scripts/windows_lab.sh stop
```

start 会在热点关闭时启动本次会话的 2.4 GHz LibrarySeatLab，按本机 B 板 MAC 查找 IP，再启动服务并打开 http://127.0.0.1:5000/ 。若热点已开启但名称不同，先手动关闭。若 B 板 IP 变化且网页离线，先 stop 再 start。stop 只关闭由脚本启动的两个项目进程，实验结束后请从 Windows 快捷设置关闭移动热点。此 Broker 允许匿名连接，仅供隔离的实验热点使用。

Windows 用户数据目录为 `%LOCALAPPDATA%\LibrarySeatLab`，含 live.sqlite、进程日志和 venv。服务运行期间保持 WSL 项目可用。若更换电脑，需在 Windows 端用 uv 创建该 venv 并安装 server/requirements.txt 和 amqtt 0.11.x。Windows 热点脚本依赖支持单会话配置的 Windows 11。更换 B 板时同步修改脚本中的 MAC。

`scripts/configure_lab.py` 生成实验专用随机密钥 data/hardware/hotspot.key 和两块板的本地 config.h。三者均不提交。不要公开这些文件及含密钥的编译产物。密钥丢失或变更需要同步更新并重新烧录两块板，日常启动无需重新生成配置。实验热点网关为 192.168.137.1，MQTT 使用 TCP 1883，CoAP 使用 UDP 5683。B 板在线后可在 Windows 项目目录设置 COAP_URL，再用该 venv 的 Python 执行 scripts/check_coap.py 验证同色回读。
