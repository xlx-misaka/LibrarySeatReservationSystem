#pragma once
#include <Arduino.h>
#include "../rgb.h"
#if __has_include("config.h")
#include "config.h"
#else
#include "config.example.h"
#endif


String mode="purple_verify";
uint32_t sampledAt=0;
float distanceCm=0;
bool valid=false;

void setupSensor(){
  Serial.begin(115200);
  pinMode(TRIG_PIN,OUTPUT);
  pinMode(ECHO_PIN,INPUT);
  digitalWrite(TRIG_PIN,LOW);
  rgb::begin(RGB_PIN);
}

bool measure(){
  static bool first=true;
  if(!first && millis()-sampledAt<1000) return false;
  first=false;
  sampledAt=millis();
  digitalWrite(TRIG_PIN,LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN,HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN,LOW);
  unsigned long us=pulseIn(ECHO_PIN,HIGH,30000);
  valid=us>0;
  distanceCm=us*0.01715f;
  Serial.printf("valid=%d cm=%.1f\n",valid,distanceCm);
  return true;
}

void paint(){
  static uint32_t previous=0;
  uint32_t color=0x1C0023;
  if(mode=="green") color=0x002300;
  if(mode=="red") color=0x230000;
  if(mode=="yellow_blink") color=(millis()/500)%2?0x231600:0;
  if(color!=previous){
    rgb::write(color>>16,color>>8,color);
    previous=color;
  }
}
