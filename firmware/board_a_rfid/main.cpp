#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include "reader.h"

WiFiClient socketA;
PubSubClient mqtt(socketA);
String eventId, payload, clientId;
uint32_t lastConnect, lastSend;

void ack(char*, byte* data, unsigned int len){
  StaticJsonDocument<512> d;
  if(deserializeJson(d,data,len) || !eventId.length() || eventId!=(d["event_id"] | "")) return;
  if(d["color"]=="blue") flash(0,0,45);
  else if(d["ok"]==true) flash(0,45,0);
  else flash(45,0,0);
  Serial.println(d["reason"] | "");
  payload="";
  eventId="";
}

void setup(){
  setupReader();
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID,WIFI_PASSWORD);
  WiFi.setAutoReconnect(true);
  clientId="reader-"+WiFi.macAddress();
  mqtt.setServer(MQTT_HOST,MQTT_PORT);
  mqtt.setCallback(ack);
  mqtt.setBufferSize(512);
  mqtt.setSocketTimeout(2);
}

void loop(){
  if(WiFi.isConnected() && !mqtt.connected() && millis()-lastConnect>=2500){
    lastConnect=millis();
    Serial.print("A IP: ");
    Serial.println(WiFi.localIP());
    if(mqtt.connect(clientId.c_str()) && mqtt.subscribe("seats/1/ack",1)){
      Serial.println("MQTT connected, subscribed seats/1/ack");
    }else{
      Serial.printf("MQTT connection/subscription failed: %d\n",mqtt.state());
      mqtt.disconnect();
    }
  }
  mqtt.loop();
  static uint32_t lastLog=0;
  if(millis()-lastLog>=3000){
    lastLog=millis();
    Serial.printf("A uptime=%lu wifi=%d mqtt=%d pending=%d\n",
      (unsigned long)lastLog,WiFi.isConnected(),mqtt.state(),payload.length()!=0);
  }
  String uid=readOnce();
  if(uid.length()){
    // 单笔在途。上一笔未确认时亮红提示稍后重刷。
    if(payload.length()){flash(45,0,0);return;}
    eventId=clientId+"-"+String(esp_random(),HEX)+"-"+String(esp_random(),HEX)+"-"+String(millis());
    StaticJsonDocument<384> d;
    d["event_id"]=eventId;
    d["card_uid"]=uid;
    d["seat_id"]=1;
    d["ts"]=millis();
    serializeJson(d,payload);
    lastSend=millis()-2000;
  }
  if(mqtt.connected() && payload.length() && millis()-lastSend>=2000){
    mqtt.publish("seats/1/swipe",payload.c_str(),false);
    lastSend=millis();
  }
  delay(3);
}
