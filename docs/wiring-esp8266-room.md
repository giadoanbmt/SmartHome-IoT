# Hướng dẫn nối mạch: Smart room ESP8266 (NodeMCU)

Firmware: env `esp8266room` (bản chính, có SRF05) hoặc `esp8266room_debug` (giữ log Serial, tắt SRF05). Sơ đồ chân lấy từ `firmware/include/pins_room.h`. Checklist thử nghiệm: `docs/hardware-test.md` phần B.

> ⚡ Rút USB/nguồn trước mỗi lần cắm hay tháo dây. Lắp **từng linh kiện một**, thử xong mới lắp tiếp.

## 1. Nguồn và breadboard

Cắm NodeMCU giữa breadboard, rồi tạo 3 đường nguồn:

| Đường | Lấy từ chân NodeMCU | Dùng cho |
|---|---|---|
| **5V** | `VIN` (có điện khi cắm USB hoặc sạc 5V) | LCD, relay, MQ-2, SRF05 |
| **3.3V** | `3V3` | DHT11, cảm biến ánh sáng |
| **GND** | `GND` (nối **chung** cho mọi linh kiện) | tất cả |

- Nguồn: sạc điện thoại **5V 1–2 A** cắm vào cổng USB của board là đủ. USB máy tính cũng chạy được khi thử, nhưng có thể sụt áp khi MQ-2, relay và LCD cùng chạy.
- **Không** cấp 5V vào chân `3V3`.

## 2. Bảng nối dây tổng hợp

| Linh kiện | Chân linh kiện | Nối vào | Ghi chú |
|---|---|---|---|
| **LCD 1602 I2C** | GND | GND | |
| | VCC | 5V (VIN) | |
| | SDA | **D2** | |
| | SCL | **D1** | |
| **DHT11** (module 3 chân) | + / VCC | 3.3V | |
| | OUT / DATA | **D3** | module đã có điện trở kéo lên |
| | − / GND | GND | |
| **Cảm biến ánh sáng 4 chân** | VCC | **3.3V** | bắt buộc 3.3V để DO không vượt 3.3V |
| | GND | GND | |
| | DO | **D0** | |
| | AO | *để trống* | |
| **Đèn 3 màu** (3 bóng riêng: đỏ, xanh dương, xanh lá) | GND | GND | |
| | R (đỏ) | **D5** | module thường có sẵn điện trở; LED rời thì thêm 220–330 Ω mỗi màu |
| | B (xanh dương) | **D6** | |
| | G (xanh lá) | **D8** | LED nối GND giữ D8 ở mức thấp lúc khởi động (đúng yêu cầu) |
| **Còi** (module 3 chân) | VCC / I/O / GND | **3.3V** / **D7** / GND | kích mức thấp, xem mục 3.5 |
| **Relay** (kích mức cao) | VCC | 5V (VIN) | |
| | GND | GND | |
| | IN | **D4** | đèn LED xanh trên NodeMCU dùng chung D4: sáng khi relay **tắt**, bình thường |
| | COM / NO | quạt + nguồn của quạt | xem mục 3.6 |
| **MQ-2** | VCC | 5V (VIN) | |
| | GND | GND | |
| | AO | cầu chia áp → **A0** | xem mục 3.7 |
| | DO | *để trống* | |
| **HY-SRF05** | VCC | 5V (VIN) | chỉ nối sau khi đã nạp bản `esp8266room` |
| | TRIG | **RX** | |
| | ECHO | cầu chia áp → **TX** | xem mục 3.8 |
| | OUT | *để trống* | |
| | GND | GND | |

Còn trống: `S1`–`S3`, `SK`, `SD2`, `SD3`, `CMD` (chân flash). **Không dùng** các chân này.

## 3. Chi tiết từng linh kiện (theo thứ tự nên lắp)

### 3.1 LCD 1602 I2C
- Sau khi cấp điện, LCD hiện `Smart Home / Booting...`, sau đó hiện nhiệt độ, độ ẩm và dòng `Net:OK`.
- Nếu đèn nền sáng mà không có chữ, vặn biến trở xanh phía sau LCD. Vẫn không có chữ thì đổi `LCD_ADDR` thành `0x3F` trong `config.h` rồi nạp lại.
- Board LCD kéo SDA/SCL lên 5V. Thường vẫn chạy được; nếu muốn an toàn hơn, dùng bộ chuyển mức I2C.

### 3.2 DHT11
- Nếu là cảm biến trần 4 chân (chưa gắn board): chân 1 VCC, chân 2 DATA (thêm điện trở 10 kΩ từ DATA lên 3.3V), chân 3 để trống, chân 4 GND.
- D3 phải ở mức HIGH lúc khởi động. **Không** nối gì kéo D3 xuống GND.

### 3.3 Cảm biến ánh sáng (LM393, 4 chân)
- Đèn LED nhỏ trên module sáng khi phòng sáng, tức là DO ở mức LOW.
- Vặn biến trở xanh để chọn mức sáng hay tối, vì đèn ngủ tự bật theo ngưỡng này.
- Nếu đèn ngủ bật khi sáng và tắt khi tối (bị ngược), đặt `LIGHT_DO_BRIGHT_IS_LOW = false` trong `config.h`.

### 3.4 Đèn 3 màu (đỏ / xanh dương / xanh lá)
```
D5 ── R (đỏ)
D6 ── B (xanh dương)
D8 ── G (xanh lá)
GND ── GND
```
- Mỗi lúc chỉ sáng **một** bóng. Web chỉ có 3 nút Đỏ / Xanh dương / Xanh lá (nút Xanh dương = kênh `#FFFF00` ở D6); màu khác (từ API) được đổi sang màu gần nhất.
- Đèn ngủ (tự bật khi tối) = bóng ở **D6** (xanh dương), độ sáng 15 %.
- Màu bị lệch: đổi lại dây 3 bóng. Dùng LED RGB 4 chân thay thế: đặt `LED_3COLOR = false` trong `config.h`.
- Tắt hết khi đáng lẽ phải sáng: module nối chung 3.3V (hiếm), đặt `RGB_COMMON_ANODE = true`.

### 3.5 Còi (module 3 chân VCC / I/O / GND, kích mức thấp)
```
3.3V ── VCC
D7   ── I/O
GND  ── GND
```
- Firmware mặc định là module **kích mức thấp** (`BUZZER_ACTIVE_LOW = true`): I/O ở mức LOW thì kêu, HIGH thì im.
- **VCC phải nối 3.3V, không nối 5V**: với 5V, mức HIGH 3.3V của board không tắt được transistor PNP trong module, nên còi kêu mãi.
- **Không cắm vào D8**: module kéo I/O lên VCC, làm D8 ở mức cao lúc khởi động. Board sẽ kẹt (`boot mode:(7,x)`, "waiting for host") và còi kêu liên tục.
- Module kích mức cao (I/O nối 3.3V thì kêu): đặt `BUZZER_ACTIVE_LOW = false`.
- Còi trần 2 chân: cần transistor NPN (S8050/2N2222), base qua 10 kΩ vào D7, emitter xuống GND, collector nối (−) còi, (+) còi lên 5V; đặt `BUZZER_ACTIVE_LOW = false`.
- **Còi passive** (chỉ kêu "tạch"): đặt `BUZZER_PASSIVE = true`.

### 3.6 Relay quạt
- Firmware mặc định relay **kích mức cao** (`RELAY_ACTIVE_LOW = false`, đúng với module đang lắp): mỗi lần khởi động D4 lên HIGH một lúc nên relay bật khoảng nửa giây rồi tắt, quạt có thể giật một cái, bình thường.
- Nếu board không khởi động sau khi nối relay (module kéo D4 xuống thấp): tháo dây IN khỏi D4 để thử lại, rồi báo lỗi.
- Module kích mức thấp (relay xanh phổ biến): đặt `RELAY_ACTIVE_LOW = true`; D4 ở mức HIGH lúc khởi động nên relay tắt.
- **Relay không nhả khi tắt** (do mức HIGH chỉ có 3.3V): dùng module có jumper `JD-VCC` (tháo jumper, nối `JD-VCC` vào 5V và `VCC` vào 3.3V), hoặc relay 3.3V.
- **Relay bị ngược** (tắt thì quạt chạy): đảo `RELAY_ACTIVE_LOW`. Quạt (+) phải ở cọc **NO**, nguồn (+) ở **COM**, NC để trống.
- Nối quạt: `COM` vào nguồn quạt (+), `NO` vào quạt (+), quạt (−) về nguồn quạt (−).
  - Thử trước với quạt hoặc LED 5V.
  - **Không** nối điện 220V khi chưa có kinh nghiệm và hộp cách điện.

### 3.7 MQ-2 qua cầu chia áp
AO của MQ-2 lên tới khoảng 5V, nên phải hạ xuống ≤ 3.3V trước khi vào A0:
```
MQ-2 AO ──[10kΩ]──┬── A0
                  │
               [20kΩ]
                  │
                 GND
```
- Không có điện trở 20 kΩ thì dùng 2 điện trở 10 kΩ nối tiếp.
- MQ-2 nóng lên là bình thường. Sau khi cấp điện, firmware chờ **120 s** để cảm biến làm nóng mới báo động.
- Hiệu chỉnh: xem giá trị `gas_raw` trên web trong không khí sạch, rồi đặt `gas_threshold` cao hơn mức nền rõ rệt (trang Cài đặt).

### 3.8 HY-SRF05 (lắp sau cùng)
```
SRF05 ECHO ──[10kΩ]──┬── TX
                     │
                  [20kΩ]
                     │
                    GND
SRF05 TRIG ─────────────── RX
```
- **ECHO vào TX, TRIG vào RX** (không ngược lại): chip USB CP2102 trên NodeMCU luôn giữ chân RX ở mức cao qua điện trở 470 Ω, nên ECHO đi qua cầu chia áp không kéo RX xuống được và SRF05 không bao giờ đo được.
- Nạp bản chính **trước**, rồi mới nối SRF05: `cd firmware && pio run -e esp8266room -t upload`.
- Lúc nạp firmware lần sau, nếu lỗi thì tháo 2 dây TX/RX ra, nạp xong cắm lại.
- Log Serial chỉ hiện vài giây đầu sau khi khởi động. Sau đó TX/RX chuyển sang cho SRF05, log dừng là bình thường.

## 4. Chân khởi động: tránh các lỗi không boot được

| Chân | Lúc khởi động phải | Không được nối |
|---|---|---|
| D3 (GPIO0) | HIGH | điện trở hay linh kiện kéo xuống GND |
| D4 (GPIO2) | HIGH | điện trở hay linh kiện kéo xuống GND |
| D8 (GPIO15) | LOW | điện trở hay linh kiện kéo lên 3.3V/5V (ví dụ module còi kích mức thấp: vì thế còi ở D7, bóng xanh lá ở D8) |

Nếu board không chạy, khởi động lại liên tục, hay LCD không lên sau khi lắp thêm linh kiện: tháo linh kiện vừa lắp ở D3, D4 hoặc D8 ra kiểm tra trước.

## 5. Thứ tự thử

1. Chỉ board: nạp `esp8266room_debug`, thấy `MQTT connected`, web hiện `room-01` online.
2. LCD → 3. DHT11 → 4. Cảm biến ánh sáng → 5. RGB → 6. Còi → 7. Relay → 8. MQ-2. Thử từng bước theo `docs/hardware-test.md` phần B.
9. Nạp `esp8266room`, rồi nối SRF05.
10. Thử gas (gas bật lửa không đốt, xa lửa) khi server đang tắt: còi, quạt và LCD vẫn phải báo động.
