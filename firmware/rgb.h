#pragma once
#include <Arduino.h>
#include <driver/rmt.h>
#include <driver/gpio.h>
#include <rom/gpio.h>
#include <soc/gpio_sig_map.h>

namespace rgb {
constexpr auto tx=RMT_CHANNEL_0, rx=RMT_CHANNEL_2;
static RingbufHandle_t samples;

inline void write(uint8_t red, uint8_t green, uint8_t blue){
  uint32_t grb = (green << 16) | (red << 8) | blue;
  rmt_item32_t bits[24]={};
  // 每个 tick 25 ns，每位 1.25 us，GRB 高位先发。
  for(int i=0;i<24;i++){
    bits[i].level0=1;
    bits[i].duration0=(grb & (1UL << (23-i))) ? 28 : 12;
    bits[i].duration1=50-bits[i].duration0;
  }
  // 给每帧留足锁存时间，回读失败时重试。
  for(int i=0;i<3;i++){
    delayMicroseconds(350);
    ESP_ERROR_CHECK(rmt_write_items(tx,bits,24,true));
    size_t bytes=0;
    auto data=(rmt_item32_t*)xRingbufferReceive(samples,&bytes,pdMS_TO_TICKS(5));
    if(data){
      uint32_t value=0;
      for(size_t j=0;j<24 && j<bytes/sizeof(*data);j++)
        value=(value<<1)|(data[j].duration0>21);
      vRingbufferReturnItem(samples,data);
      if(value==grb && bytes>=24*sizeof(*data)) return;
    }
    if(i==2) Serial.printf("RGB readback failed %06lX\n",(unsigned long)grb);
  }
}

inline void begin(int number){
  auto pin=static_cast<gpio_num_t>(number);
  pinMode(pin,OUTPUT);
  digitalWrite(pin,LOW);
  delay(10);
  gpio_set_drive_capability(pin,GPIO_DRIVE_CAP_2);
  auto input = rmt_config_t RMT_DEFAULT_CONFIG_RX(pin,rx);
  input.clk_div=2;
  input.rx_config.filter_en=false;
  input.rx_config.idle_threshold=4000;
  ESP_ERROR_CHECK(rmt_config(&input));
  ESP_ERROR_CHECK(rmt_driver_install(rx,2048,0));
  ESP_ERROR_CHECK(rmt_get_ringbuf_handle(rx,&samples));
  auto output = rmt_config_t RMT_DEFAULT_CONFIG_TX(pin,tx);
  output.clk_div=2;
  ESP_ERROR_CHECK(rmt_config(&output));
  ESP_ERROR_CHECK(rmt_driver_install(tx,0,0));
  ESP_ERROR_CHECK(gpio_set_direction(pin,GPIO_MODE_INPUT_OUTPUT));
  gpio_matrix_in(pin,RMT_SIG_IN0_IDX,false);
  gpio_matrix_out(pin,RMT_SIG_OUT0_IDX,false,false);
  ESP_ERROR_CHECK(rmt_rx_start(rx,true));
  write(0,0,0);
}
}
