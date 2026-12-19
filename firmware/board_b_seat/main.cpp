#include <WiFi.h>
#include <WiFiUdp.h>
#include <ArduinoJson.h>
#include "sensor.h"

WiFiUDP udp;
uint32_t lastPoll=0;

// CoAP UDP 子集。处理短报文、单段路径、CON/NON、0–8 字节 Token。
int extended(uint8_t *p,int &i,int n,int v){
  if(v<13) return v;
  if(v==13 && i<n) return 13+p[i++];
  if(v==14 && i+2<=n){i+=2;return 269+p[i-2]*256+p[i-1];}
  return -1;
}

void serve(){
  int n=udp.parsePacket();
  if(!n) return;
  uint8_t p[512];
  int got=udp.read(p,sizeof(p));
  if(n!=got || n<4 || (p[0]>>6)!=1 || (p[0]&32)) return;
  int token=p[0]&15, i=4+token, opt=0;
  if(token>8 || i>n) return;
  String path;
  while(i<n && p[i]!=255){
    int h=p[i++];
    int delta=extended(p,i,n,h>>4);
    int len=extended(p,i,n,h&15);
    if(delta<0 || len<0 || i+len>n) return;
    opt+=delta;
    if(opt==11){
      path+="/";
      for(int j=0;j<len;j++) path+=(char)p[i+j];
    }
    i+=len;
  }
  StaticJsonDocument<384> d;
  int code=132; // 4.04
  if(path=="/seat" && p[1]==1){
    lastPoll=millis();
    code=69; // 2.05
    d["seat_id"]=1;
    if(valid) d["distance_cm"]=distanceCm;
    else d["distance_cm"]=nullptr;
    d["occupied"]=valid && distanceCm<=THRESHOLD_CM;
    d["valid"]=valid;
    d["uptime_ms"]=sampledAt;
  }else if(path=="/indicator" && p[1]==3){
    code=128;
    StaticJsonDocument<192> input;
    if(i+1<n && !deserializeJson(input,p+i+1,n-i-1)){
      String m=input["mode"] | "";
      if(m=="green" || m=="red" || m=="yellow_blink" || m=="purple_verify"){
        mode=m;
        paint();
        code=68; // 2.04
      }
    }
  }
  d["indicator"]=mode;
  p[0]=(p[0]&16?0x50:0x60)|token;
  p[1]=code;
  i=4+token;
  p[i++]=0xc1; p[i++]=50; p[i++]=255; // application/json
  int size=serializeJson(d,p+i,sizeof(p)-i);
  udp.beginPacket(udp.remoteIP(),udp.remotePort());
  udp.write(p,i+size);
  udp.endPacket();
}

void setup(){
  setupSensor();
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID,WIFI_PASSWORD);
  WiFi.setAutoReconnect(true);
}

void loop(){
  static bool listening=false;
  measure();
  // 后台失联时不持续展示过期的绿灯。
  if(!WiFi.isConnected() || millis()-lastPoll>4000) mode="purple_verify";
  paint();
  if(WiFi.isConnected()){
    if(!listening){
      listening=udp.begin(COAP_PORT);
      if(listening) Serial.println(WiFi.localIP());
    }
    if(listening) serve();
  }else if(listening){
    udp.stop();
    listening=false;
  }
  delay(2);
}
