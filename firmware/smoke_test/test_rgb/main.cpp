#include <Arduino.h>
#include <driver/rmt.h>
#include <driver/gpio.h>
#include <rom/gpio.h>
#include <soc/gpio_sig_map.h>

constexpr auto pin=GPIO_NUM_8;
constexpr auto tx=RMT_CHANNEL_0, rx=RMT_CHANNEL_2;
RingbufHandle_t samples;

// GPIO8 同时收发，回读引脚波形。不能据此判断灯珠实际发光。
void setup(){
  Serial.begin(115200);
  pinMode(pin, INPUT_PULLDOWN);
  delay(10);
  int low=digitalRead(pin);
  pinMode(pin, INPUT_PULLUP);
  delay(10);
  int high=digitalRead(pin);
  Serial.printf("GPIO8 input pull-down=%d pull-up=%d\n",low,high);
  pinMode(pin, OUTPUT);
  gpio_set_drive_capability(pin,GPIO_DRIVE_CAP_0);
  gpio_set_direction(pin,GPIO_MODE_INPUT_OUTPUT);
  for(int n=0;n<4;n++){
    digitalWrite(pin,n&1);
    delayMicroseconds(10);
    int level=digitalRead(pin);
    gpio_set_direction(pin,GPIO_MODE_INPUT);
    Serial.printf("GPIO8 drive=%d read=%d\n",n&1,level);
    gpio_set_direction(pin,GPIO_MODE_INPUT_OUTPUT);
  }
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
}

void loop(){
  static unsigned phase=0;
  const uint32_t grb[]={0x006000,0x600000,0x000060,0};
  const char *label[]={"RED","GREEN","BLUE","OFF"};
  unsigned color=phase%4, profile=(phase/4)%3;
  int count=profile==2?32:24;
  uint32_t expected=grb[color]<<(count-24);
  rmt_item32_t bits[32]={};
  for(int i=0;i<count;i++){
    bool one=(expected>>(count-i-1))&1;
    bits[i].level0=1;
    bits[i].duration0=one?(profile?28:32):(profile?12:16);
    bits[i].duration1=50-bits[i].duration0;
  }
  int good=0, pulses=0;
  uint32_t value=0;
  for(int repeat=0;repeat<20;repeat++){
    ESP_ERROR_CHECK(rmt_write_items(tx,bits,count,true));
    size_t bytes=0;
    auto data=(rmt_item32_t*)xRingbufferReceive(samples,&bytes,pdMS_TO_TICKS(10));
    if(data){
      value=0;
      pulses=0;
      for(size_t i=0;i<bytes/sizeof(*data);i++){
        if(!data[i].duration0) break;
        if(!repeat && phase==0 && i<35) Serial.printf("%u/%u ",data[i].duration0,data[i].duration1);
        if(data[i].level0){
          value=(value<<1)|(data[i].duration0>21);
          pulses++;
        }
        if(!data[i].duration1 || pulses>=count) break;
        if(data[i].level1){
          value=(value<<1)|(data[i].duration1>21);
          pulses++;
        }
        if(pulses>=count) break;
      }
      if(pulses==count && value==expected) good++;
      vRingbufferReturnItem(samples,data);
    }
    delay(50);
  }
  Serial.printf("GPIO8 profile=%u %s pulses=%d received=%08lX match=%d/20\n",
                profile,label[color],pulses,(unsigned long)value,good);
  phase++;
}
