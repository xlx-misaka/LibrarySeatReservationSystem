#pragma once
#include <Arduino.h>
#include <MFRC522.h>
#include <SPI.h>
#include "../rgb.h"
#if __has_include("config.h")
#include "config.h"
#else
#include "config.example.h"
#endif

MFRC522 reader(SS_PIN, RST_PIN);
uint32_t flashDuration;
uint32_t flashStart;

void configureReader(){
  reader.PCD_Init();
  // PCD_Init 可能把 RST 改为输入，运行期间保持高电平。
  pinMode(RST_PIN,OUTPUT);
  digitalWrite(RST_PIN,HIGH);
}

void initRadio(){
  SPI.begin(SCK_PIN,MISO_PIN,MOSI_PIN,SS_PIN);
  configureReader();
  reader.PCD_DumpVersionToSerial();
}

void setupReader(){
  Serial.begin(115200);
  // 初始化灯控时保持 RC522 复位，随后再启动 SPI。
  pinMode(RST_PIN,OUTPUT);
  digitalWrite(RST_PIN,LOW);
  rgb::begin(RGB_PIN);
  digitalWrite(RST_PIN,HIGH);
  delay(60);
  initRadio();
}

void flash(int r,int g,int b,uint32_t duration=450){
  rgb::write(r,g,b);
  flashDuration=duration;
  flashStart=millis();
}

bool radioReady(){
  byte version=reader.PCD_ReadRegister(MFRC522::VersionReg);
  byte tx=reader.PCD_ReadRegister(MFRC522::TxControlReg);
  return (version==0x92 || version==0x91 || version==0x90 || version==0x88)
      && (tx & 3)==3 && reader.PCD_ReadRegister(MFRC522::TModeReg)==0x80;
}

void recoverRadio(){
  digitalWrite(SS_PIN,HIGH);
  digitalWrite(RST_PIN,LOW);
  delay(10);
  digitalWrite(RST_PIN,HIGH);
  delay(60);
  configureReader();
  Serial.printf("RFID reset, ready=%d\n",radioReady());
}

String readOnce(){
  static bool held=false;
  static uint8_t missing=0, errors=0;
  static uint32_t last=0, lastReset=0, lastLog=0;
  static unsigned scans=0, timeouts=0, selects=0, failures=0;
  if(flashDuration && millis()-flashStart>=flashDuration) flash(0,0,0,0);
  if(millis()-last<100) return "";
  last=millis();
  if(last-lastLog>=3000){
    Serial.printf("RFID version=%02X tx=%02X held=%d scans=%u timeout=%u select=%u fail=%u\n",
      reader.PCD_ReadRegister(MFRC522::VersionReg),
      reader.PCD_ReadRegister(MFRC522::TxControlReg),held,scans,timeouts,selects,failures);
    lastLog=last;
    scans=timeouts=selects=failures=0;
  }
  // 通信故障不算移卡。只复位读卡器，保留防重复状态及 MQTT 在途事件。
  if(!radioReady() || errors>=5){
    missing=0;
    if(last-lastReset>=2000){
      lastReset=last;
      recoverRadio();
      errors=0;
    }
    return "";
  }
  scans++;
  // HALT 后仍用 WUPA 探测在场，连续三次无应答才重新布防。
  byte atqa[2], len=2;
  auto status=reader.PICC_WakeupA(atqa,&len);
  if(status==MFRC522::STATUS_TIMEOUT){
    // 库的主机等待超时与芯片 TimerIRq 共用同一返回值。仅后者表示正常无卡。
    if(!(reader.PCD_ReadRegister(MFRC522::ComIrqReg)&1) || !radioReady()){
      missing=0;
      failures++;
      errors++;
      return "";
    }
    timeouts++;
    errors=0;
    if(held && ++missing>=3){
      held=false;
      missing=0;
      Serial.println("RFID removed, ready");
    }
    return "";
  }
  missing=0;
  if((status!=MFRC522::STATUS_OK && status!=MFRC522::STATUS_COLLISION)
      || !reader.PICC_ReadCardSerial()){
    errors++;
    failures++;
    return "";
  }
  errors=0;
  selects++;
  String card;
  for(byte i=0;i<reader.uid.size;i++){
    char hex[3];
    snprintf(hex,sizeof(hex),"%02X",reader.uid.uidByte[i]);
    card+=hex;
  }
  reader.PICC_HaltA();
  reader.PCD_StopCrypto1();
  if(held) return "";
  held=true;
  Serial.println(card);
  return card;
}
