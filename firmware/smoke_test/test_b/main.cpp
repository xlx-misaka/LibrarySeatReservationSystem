#include "../../board_b_seat/sensor.h"

// 仅在自检中监视 Echo，保留正式固件原有的测距逻辑。
volatile uint32_t changes=0;

void IRAM_ATTR echoChanged(){
  changes++;
}

void setup(){
  setupSensor();
  attachInterrupt(digitalPinToInterrupt(ECHO_PIN),echoChanged,CHANGE);
  Serial.printf("Trig=%d Echo=%d threshold=%.1f cm\n",TRIG_PIN,ECHO_PIN,THRESHOLD_CM);
}

void loop(){
  int before=digitalRead(ECHO_PIN);
  uint32_t start=changes;
  if(measure()){
    int after=digitalRead(ECHO_PIN);
    mode=!valid?"purple_verify":distanceCm<=THRESHOLD_CM?"red":"green";
    paint();
    // 延时观察超出 30 ms 测距窗口后 Echo 是否恢复。
    delay(50);
    Serial.printf("Echo idle=%d end=%d later=%d edges=%lu mode=%s\n",
                  before,after,digitalRead(ECHO_PIN),(unsigned long)(changes-start),mode.c_str());
  }
  delay(5);
}
