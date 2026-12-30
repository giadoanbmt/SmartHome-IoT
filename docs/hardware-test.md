# Checklist đấu dây & thử nghiệm phần cứng

Dùng cho lần lắp ESP32 thật đầu tiên (phase 1 "Hardware test pending"). Làm theo thứ tự: mỗi bước chỉ thêm một linh kiện, kiểm tra xong mới sang bước sau. Sơ đồ chân và lưu ý điện áp: `README.md` (Hardware, Wiring notes).

Quy ước: **⚡ = rút điện trước khi làm**. Lệnh theo dõi MQTT dùng ở nhiều bước:

```bash
cd infra
docker compose exec mosquitto mosquitto_sub -u backend -P <pw> -t 'home/esp32-01/#' -v      # terminal A
# gửi lệnh thử (terminal B), id bất kỳ:
docker compose exec mosquitto mosquitto_pub -u backend -P <pw> -t home/esp32-01/cmd/door -m '{"id":"t1","action":"open"}'
```

Firmware vẫn chạy khi chưa cắm đủ linh kiện: thiếu DHT11 sẽ có event `sensor_error`, thiếu SRF05 thì `distance_cm: null`. Chuyện đó bình thường ở các bước đầu.

---

## 0. Chuẩn bị

- [ ] Có đồng hồ vạn năng, breadboard, dây Dupont, nguồn 5V riêng (≥ 2 A) cho servo và relay.
- [ ] Điện trở: 2 bộ chia áp (10 kΩ + 20 kΩ) cho MQ-2 AO và SRF05 ECHO; 3 × 220–330 Ω cho LED RGB; 10 kΩ cho LDR (và cho DHT11 nếu là cảm biến trần).
- [ ] Xác định loại module rồi sửa `firmware/include/config.h`:
  - [ ] Relay kích mức thấp hay cao → `RELAY_ACTIVE_LOW`
  - [ ] LED RGB anode chung hay cathode chung → `RGB_COMMON_ANODE`
  - [ ] Còi active (kêu khi cấp DC) hay passive → `BUZZER_PASSIVE`
  - [ ] Địa chỉ LCD (`0x27` hoặc `0x3F`) → `LCD_ADDR`
- [ ] Tạo `firmware/include/secrets.h` từ `secrets.example.h`: WiFi, `MQTT_HOST` = IP LAN của máy chạy Docker, `MQTT_PASSWORD` = `MQTT_DEVICE_PASSWORD`.
- [ ] `infra/.env` có `MQTT_BIND=0.0.0.0`; firewall macOS cho phép cổng 1883. Kiểm tra từ máy khác (hoặc điện thoại) trong LAN: `nc -vz <ip> 1883`.
- [ ] Hạ tầng đã chạy: `cd infra && docker compose up -d`, backend và frontend đã chạy (xem README). Tắt simulator, vì nó dùng cùng `device_id`.
- [ ] ESP32 cấp nguồn qua USB. Dùng cáp USB có dây dữ liệu, không dùng cáp chỉ để sạc.

## 1. Chỉ ESP32 (không linh kiện)

- [ ] `cd firmware && pio run -t upload && pio device monitor`
- [ ] Serial in ra `MQTT connected`. Nếu thấy `MQTT connect failed, rc=…`:
  - `rc=-2`: không tới được broker (sai IP, bị firewall chặn, hoặc `MQTT_BIND` đang là 127.0.0.1)
  - `rc=4` hoặc `rc=5`: sai user/password, hoặc `DEVICE_ID` khác `MQTT_DEVICE_USER`
- [ ] Terminal A thấy `home/esp32-01/status online`, event `boot`, `state` (retained), và `telemetry` mỗi 2 s.
- [ ] `ts` trong telemetry là số (NTP đã đồng bộ), không phải `null`. Nếu vẫn `null` sau 1 phút, kiểm tra mạng có ra được Internet không.
- [ ] Dashboard web hiện thiết bị **online**.
- [ ] Rút USB → sau khoảng 15–30 s dashboard chuyển **offline** (LWT) và có cảnh báo `device_offline`. Cắm lại → online, cảnh báo tự đóng.

## 2. Nguồn chung

- [ ] ⚡ Nối GND của nguồn 5V riêng với GND của ESP32 (**bắt buộc**).
- [ ] Đo bằng đồng hồ: đường 5V nằm trong khoảng 4.8–5.2 V; chân 3V3 của ESP32 nằm trong khoảng 3.2–3.4 V.
- [ ] Không nối 5V của nguồn ngoài vào chân 3V3 của ESP32.

## 3. LCD 1602 I2C (SDA 21, SCL 22)

- [ ] ⚡ VCC 5V, GND, SDA → 21, SCL → 22 (nên có bộ chuyển mức, xem README).
- [ ] Khi khởi động, LCD hiện `Smart Home / Booting...`, sau đó chuyển sang `T:--.-C H:--%` và dòng 2 luân phiên giữa `Gas warmup …s` và `Lt:…% Net:OK`.
- [ ] Nếu đèn nền sáng mà không có chữ, vặn biến trở độ tương phản phía sau module.
- [ ] Nếu vẫn không có chữ, đổi `LCD_ADDR` sang `0x3F`, nạp lại firmware.
- [ ] `Net:` hiện `OK` khi MQTT đã kết nối, `MQTT?` khi có WiFi nhưng chưa vào được broker, `WiFi?` khi chưa có WiFi.

## 4. DHT11 (chân 4)

- [ ] ⚡ VCC **3.3V**, GND, DATA → 4 (pull-up 10 kΩ nếu là cảm biến trần).
- [ ] Sau khoảng 5 s LCD hiện nhiệt độ và độ ẩm hợp lý (ví dụ `T:28.0C H:70%`); telemetry có `temp_c` và `humidity` khác `null`.
- [ ] Hà hơi hoặc nắm tay quanh cảm biến → độ ẩm và nhiệt độ tăng trong vòng 10–20 s.
- [ ] Rút dây DATA → sau khoảng 15 s có event `sensor_error` (`detail: dht11`) và cảnh báo trên web. Cắm lại thì giá trị trở về.

## 5. LDR (chân 34)

- [ ] ⚡ Cầu chia áp: 3.3V — LDR — điểm giữa → GPIO34 — 10 kΩ — GND (LDR nằm phía 3.3V tương ứng `LDR_BRIGHT_IS_HIGH = true`).
- [ ] Phòng sáng: `light_pct` ở mức cao (ví dụ 60–90). Che tay kín: `light_pct` giảm xuống thấp (< 20).
- [ ] Nếu sáng mà giá trị lại thấp (bị ngược), đảo vị trí LDR và điện trở, hoặc đặt `LDR_BRIGHT_IS_HIGH = false`.
- [ ] Ghi lại giá trị lúc sáng và lúc tối để chọn `light_threshold_pct` (mặc định 25).

## 6. LED RGB (R 25, G 33, B 32)

- [ ] ⚡ Mỗi chân màu đi qua một điện trở 220–330 Ω. Chân chung nối GND (cathode chung) hoặc 3.3V (anode chung, khi đó đặt `RGB_COMMON_ANODE = true`).
- [ ] Khi khởi động, LED sáng màu cam (`#FF8800`, độ sáng 80 %).
- [ ] Trang Điều khiển: đổi sang đỏ, xanh lá, xanh dương → LED đổi đúng màu. Nếu màu bị lệch, kiểm tra thứ tự chân R/G/B; nếu LED tắt khi mong đợi sáng, cờ anode/cathode đang sai.
- [ ] Độ sáng 0 → LED tắt hẳn; 100 → sáng nhất.
- [ ] Che LDR → LED chuyển sang **trắng sáng tối đa** (đèn sân), `state.yard_light = true`. Bỏ tay ra → LED trở lại màu đã chọn.

## 7. Còi (chân 27)

- [ ] ⚡ Dùng module còi có transistor, hoặc tự thêm transistor NPN. Không nối thẳng còi trần vào GPIO.
- [ ] Trang Điều khiển → bật còi: còi kêu ngắt quãng (0.4 s kêu, 0.4 s tắt), `state.buzzer = true`. Tắt → im.
- [ ] Nếu còi chỉ kêu "tạch" nhỏ, có thể đó là còi passive: đặt `BUZZER_PASSIVE = true`. Nếu còi kêu liên tục ngay từ khi cấp điện, kiểm tra mức kích của module.

## 8. Relay quạt (chân 26)

- [ ] ⚡ Relay lấy nguồn **5V riêng**, IN → 26, GND chung. Nếu module có jumper JD-VCC, tháo jumper ra: JD-VCC nối 5V ngoài, VCC nối 3.3V của ESP32.
- [ ] Ban đầu **chưa** nối tải 220V. Thử với quạt hoặc LED 5V nối qua tiếp điểm COM/NO.
- [ ] Khi khởi động relay không "tạch" và đang ở trạng thái tắt.
- [ ] Bật quạt trên web → relay đóng, `state.relay = true`. Tắt → relay nhả.
- [ ] **Relay không nhả khi tắt**: đây là vấn đề kích 3.3V (xem README); xử lý theo JD-VCC hoặc transistor. **Relay bị ngược** (tắt thì đóng): đổi `RELAY_ACTIVE_LOW`.
- [ ] Nếu sau này đóng cắt tải 220V: dây phải được cách điện kín, và mọi đấu nối phải làm khi đã ngắt điện lưới.

## 9. Servo cửa (chân 13)

- [ ] ⚡ Dây đỏ nối 5V **nguồn riêng**, dây nâu/đen nối GND chung, dây cam (tín hiệu) nối 13. Không cấp nguồn servo từ chân 5V/VIN của ESP32.
- [ ] Khi khởi động, servo về góc 0° (đóng).
- [ ] Mở cửa trên web → `state.door` đi từ `moving` sang `open` (khoảng 0.7 s), servo quay 90°. Đóng cửa → về 0°.
- [ ] Theo dõi Serial trong lúc servo quay: ESP32 **không** khởi động lại (brownout). Nếu có reset, tức là nguồn yếu hoặc thiếu GND chung; thêm tụ 470–1000 µF giữa 5V và GND gần servo.
- [ ] Nếu cửa chưa mở đủ hoặc đóng chưa kín, chỉnh `DOOR_OPEN_ANGLE` và `DOOR_CLOSED_ANGLE`.

## 10. HY-SRF05 (TRIG 5, ECHO 18)

- [ ] ⚡ VCC 5V, GND, TRIG → 5. ECHO → **cầu chia áp** (ECHO — 10 kΩ — GPIO18 — 20 kΩ — GND).
- [ ] Đo điện áp tại GPIO18 trong lúc cảm biến chạy: không vượt quá 3.3 V.
- [ ] Đặt vật ở 20, 50, 100 cm → `distance_cm` lệch không quá ±2–3 cm. Không có vật trong tầm → `null`.
- [ ] Đưa tay lại gần hơn 30 cm (`presence_distance_cm`) → sau khoảng 1 s có event `presence_detected`, `state.presence = true`, và cảnh báo `presence` trên web. Rút tay ra xa hơn 40 cm → `presence_cleared`.
- [ ] Bật `auto_open_gate` trong trang Cài đặt → khi có người, cửa tự mở; người đi rồi thì cửa tự đóng sau 5 s. Gửi lệnh đóng/mở thủ công thì chế độ tự đóng bị huỷ.

## 11. MQ-2 (chân 35) và luật an toàn gas

- [ ] ⚡ VCC 5V, GND, AO → **cầu chia áp** → GPIO35. Đo AO sau cầu chia: không vượt quá 3.3 V.
- [ ] Trong 120 s đầu sau khởi động: LCD hiện `Gas warmup …s`, telemetry có `gas_warmup: true`, chưa có cảnh báo gas.
- [ ] Ghi lại `gas_raw` trong không khí sạch sau khi làm nóng (cảm biến mới nên để chạy vài giờ, tốt nhất 24 h). Đặt `gas_threshold` cao hơn mức nền rõ rệt (ví dụ nền 400 thì ngưỡng khoảng 1200), lưu ở trang Cài đặt.
- [ ] Thử gas: xả **gas bật lửa không đốt**, ở chỗ thoáng, xa lửa, mỗi lần 1–2 giây. Kết quả mong đợi:
  - [ ] LCD: `!! GAS LEAK !!`
  - [ ] Còi kêu ngắt quãng, relay quạt bật (`auto_fan_on_gas`)
  - [ ] Event `gas_alarm`, cảnh báo `gas_leak` trên web trong khoảng 2 s, Telegram (nếu đã cấu hình)
- [ ] Trong lúc báo động, bấm tắt còi trên web → còi im, LCD hiện `muted`, quạt **vẫn chạy**. Thử tắt quạt → bị từ chối với lỗi `gas_alarm_active`.
- [ ] Gas tan (giá trị xuống dưới ngưỡng − 200) → event `gas_clear`, còi tắt, quạt trở về trạng thái trước báo động, cảnh báo tự đóng.

## 12. An toàn khi mất server (quan trọng)

- [ ] `docker compose stop mosquitto` → LCD hiện `Net:MQTT?`.
- [ ] Thử gas lần nữa: còi, quạt và LCD **vẫn báo động** khi không có server.
- [ ] Che LDR, đưa tay gần SRF05: đèn sân và nhận diện người vẫn hoạt động.
- [ ] `docker compose start mosquitto` → ESP32 tự kết nối lại trong khoảng 5–10 s, dashboard hiện trạng thái đúng thực tế.
- [ ] Tắt router WiFi trong 1 phút rồi bật lại → ESP32 tự kết nối lại mà không cần reset.

## 13. Cấu hình từ web

- [ ] Trang Cài đặt: đổi `telemetry_interval_ms` thành 5000 → telemetry chậm lại còn 5 s một lần; `state.config_version` tăng và web báo đã áp dụng.
- [ ] Rút điện ESP32 rồi cắm lại → cấu hình vẫn giữ (lưu trong NVS) và `config_version` không đổi.

## 14. Chạy thử lâu

- [ ] Để chạy 24 h với đủ linh kiện. Sau đó kiểm tra:
  - [ ] Biểu đồ lịch sử không có khoảng trống lớn bất thường.
  - [ ] Serial không có reset ngoài ý muốn (`uptime_s` tăng liên tục).
  - [ ] `rssi` thường cao hơn −75 dBm (nếu thấp hơn, đặt ESP32 gần router hơn).
  - [ ] Không có cảnh báo `sensor_error` hoặc `device_offline` lặp lại.
  - [ ] Relay, servo và nguồn không nóng bất thường.

## Ghi kết quả

| Bước | Đạt | Ghi chú (giá trị đo, chỉnh sửa config.h) |
|---|---|---|
| 1 ESP32 + MQTT | | |
| 3 LCD | | địa chỉ: |
| 4 DHT11 | | |
| 5 LDR | | sáng: / tối: |
| 6 RGB | | anode/cathode: |
| 7 Còi | | active/passive: |
| 8 Relay | | active-low: |
| 9 Servo | | góc mở/đóng: |
| 10 SRF05 | | sai số: |
| 11 MQ-2 | | nền: / ngưỡng: |
| 12 Mất server | | |
| 13 Config | | |
| 14 24 h | | |

Khi tất cả các bước đạt, cập nhật dòng phase 1 trong `docs/plan.md`: bỏ "Hardware test pending".

---

# Phần B: smart room (ESP8266, `room-01`)

Pin map và lưu ý: README, mục "Smart room (ESP8266 bedroom node)".

- [ ] Chuẩn bị: `secrets.h` với `DEVICE_ID "room-01"`, `infra/.env` có `MQTT_DEVICE_USER=room-01` (tạo lại container mosquitto), đã chạy migration capabilities. Tắt ESP32 và simulator cùng id.
- [ ] Nạp bản debug trước: `pio run -e esp8266room_debug -t upload && pio device monitor`. Log hiện WiFi/MQTT connected. Bản debug tắt SRF05.
- [ ] Trên web, thiết bị `room-01` không có cửa/cổng, không có ô ngưỡng sáng (hiện "Sáng/Tối"), đèn tự động gọi là "Đèn ngủ". Gửi lệnh cửa bằng API -> 409 `unsupported_actuator`.
- [ ] LCD (D1/D2): hiện `Smart Room`, rồi nhiệt độ/ẩm. DHT11 (D3): có `temp_c`.
- [ ] Relay (D4): khi cấp nguồn/reset **không** kêu tách (HIGH lúc boot = tắt). Bật/tắt quạt từ web.
- [ ] Còi (module 3 chân: VCC 3.3V, I/O D7, kích mức thấp): im lúc boot. Thử còi từ web: kêu ngắt quãng, tắt thì im. Nếu ngược (kêu khi tắt), đặt `BUZZER_ACTIVE_LOW = false`.
- [ ] Đèn 3 màu (D5 đỏ / D6 xanh dương / D8 xanh lá): bấm Đỏ, Xanh dương, Xanh lá trên trang Điều khiển -> sáng đúng bóng, mỗi lúc một bóng. Nếu đèn ngủ đang bật (trời tối), tắt "Tự bật đèn ngủ" trong Cài đặt trước.
- [ ] Cảm biến sáng (D0): che tay -> `light_pct` 0, `yard_light` bật, đèn ngủ bóng D6 (xanh dương) mờ; chiếu đèn -> `light_pct` 100, LED về màu đã chọn. Nếu ngược: đổi `LIGHT_DO_BRIGHT_IS_LOW`. Chỉnh độ nhạy bằng biến trở trên module.
- [ ] MQ-2 (A0 qua cầu chia 10k/20k): `gas_raw` nằm trong 0-4095, đo A0 không vượt 3.3 V. Làm lại mục 11 (warm-up, ngưỡng, thử gas, tắt còi, quạt không tắt được khi báo động).
- [ ] An toàn khi mất server (mục 12) với `room-01`. Thêm: dừng mosquitto trong lúc thử gas, còi/quạt/LCD vẫn báo động; trong lúc gas >= 80 % ngưỡng, thiết bị không thử kết nối lại (không bị khựng).
- [ ] Nạp bản thường: `pio run -e esp8266room -t upload` (nếu lỗi nạp, rút dây SRF05 khỏi TX/RX; TRIG -> RX, ECHO qua chia áp -> TX). Sau khi log kết thúc (~5 s sau khi MQTT nối, tối đa 60 s) SRF05 hoạt động: đưa tay trước cảm biến < 30 cm -> event `presence_detected`, `distance_cm` có giá trị.
- [ ] Khởi động lại thiết bị: cấu hình (ngưỡng gas...) giữ nguyên (LittleFS).
- [ ] Chạy lâu 24 h: heap/uptime ổn định, không tự reset (`uptime_s` tăng liên tục).
