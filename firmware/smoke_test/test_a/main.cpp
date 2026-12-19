#include "../../board_a_rfid/reader.h"
#include <driver/gpio.h>

// 单独读取版本寄存器，对比低速和默认时钟下的响应。
byte versionAt(uint32_t hz){
  SPI.beginTransaction(SPISettings(hz,MSBFIRST,SPI_MODE0));
  digitalWrite(SS_PIN,LOW);
  SPI.transfer(0x80 | MFRC522::VersionReg);
  byte result=SPI.transfer(0);
  digitalWrite(SS_PIN,HIGH);
  SPI.endTransaction();
  return result;
}

bool checkReader(){
  byte slow=versionAt(400000);
  byte normal=reader.PCD_ReadRegister(MFRC522::VersionReg);
  Serial.printf("Version 400kHz=%02X 4MHz=%02X ",slow,normal);
  if(slow==normal && (normal==0x90 || normal==0x91 || normal==0x92 || normal==0x88)){
    Serial.println("RFID ready");
    return true;
  }
  // 检查读卡器选中时，返回线是否仍随弱上拉、下拉改变。
  gpio_set_pull_mode((gpio_num_t)MISO_PIN,GPIO_PULLUP_ONLY);
  delay(2);
  byte up=versionAt(400000);
  gpio_set_pull_mode((gpio_num_t)MISO_PIN,GPIO_PULLDOWN_ONLY);
  delay(2);
  byte down=versionAt(400000);
  gpio_set_pull_mode((gpio_num_t)MISO_PIN,GPIO_FLOATING);
  Serial.printf("RFID error MISO pullup=%02X pulldown=%02X\n",up,down);
  return false;
}

void testColor(uint8_t r,uint8_t g,uint8_t b){
  for(int i=0;i<30;i++){
    rgb::write(r,g,b);
    delay(50);
  }
}

void setup(){
  Serial.begin(115200);
  pinMode(RST_PIN,OUTPUT);
  digitalWrite(RST_PIN,LOW);
  rgb::begin(RGB_PIN);
  Serial.println("RFID reset: RED 300ns, BLUE 300ns");
  testColor(96,0,0);
  testColor(0,0,96);
  digitalWrite(RST_PIN,HIGH);
  delay(60);
  initRadio();
  Serial.println("RFID active: YELLOW 300ns, GREEN 300ns");
  testColor(96,96,0);
  testColor(0,96,0);
  testColor(0,0,0);
}

void loop(){
  static bool ready=false;
  static uint32_t lastCheck=0;
  if(!ready || millis()-lastCheck>=2000){
    if(!ready){
      digitalWrite(SS_PIN,HIGH);
      pinMode(RST_PIN,OUTPUT);
      digitalWrite(RST_PIN,LOW);
      delay(10);
      digitalWrite(RST_PIN,HIGH);
      delay(60);
      reader.PCD_Init();
      delay(10);
    }
    ready=checkReader();
    lastCheck=millis();
    if(!ready){
      flash(90,0,0);
      delay(500);
      flash(0,0,90);
      delay(500);
      flash(0,0,0,0);
      return;
    }
  }
  if(readOnce().length()) flash(0,100,0,2000);
  delay(5);
}
