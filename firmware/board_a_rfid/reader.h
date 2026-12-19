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

void initRadio(){
  SPI.begin(SCK_PIN,MISO_PIN,MOSI_PIN,SS_PIN);
  reader.PCD_Init();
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

String readOnce(){
  static bool held=false;
  static uint8_t missing=0;
  static uint32_t last=0;
  if(flashDuration && millis()-flashStart>=flashDuration) flash(0,0,0,0);
  if(millis()-last<100) return "";
  last=millis();
  // HALT 后仍用 WUPA 探测在场，连续三次无应答才重新布防。
  byte atqa[2], len=2;
  auto status=reader.PICC_WakeupA(atqa,&len);
  if(status==MFRC522::STATUS_TIMEOUT){
    if(++missing>=3){held=false; missing=0;}
    return "";
  }
  missing=0;
  if(!reader.PICC_ReadCardSerial()) return "";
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
