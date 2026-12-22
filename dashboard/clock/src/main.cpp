// Optional local Wi-Fi clock, using the existing STM32 time command only.
// Never tie this output to the stock radio TX. Use a separate, isolated RX path.
#include <Arduino.h>
#include <WiFi.h>
#include <esp_sntp.h>
#include "packet.h"
#if __has_include("clock-network.h")
#include "clock-network.h"
#define LOCAL_NETWORK 1
#endif
#ifndef CLOCK_TX
#define CLOCK_TX 17
#endif
#ifndef CLOCK_TZ
#define CLOCK_TZ "UTC0"
#endif
static volatile bool synced=false;
static void updated(struct timeval*){synced=true;}
static bool armed=false;
static bool hasSync=false;
static uint32_t lastSent=0;
static bool sent=false;
static bool retry=false;
static char line[116]={};
static size_t used=0;
static bool overflow=false;
static void provision(){
    if(!strcmp(line,"ARM")){
        armed=true;sent=false;Serial.println("Time output enabled until reboot.");return;
    }
    if(!strcmp(line,"STOP")){
        if(armed)Serial1.end();
        armed=false;sent=false;Serial.println("Time output disabled.");return;
    }
    if(strncmp(line,"JOIN ",5)){Serial.println("JOIN ssid<TAB>password, ARM or STOP");return;}
    char *ssid=line+5,*pass=strchr(ssid,'\t');
    if(!pass){Serial.println("Missing tab separator.");return;}
    *pass++=0;
    if(!*ssid||strlen(ssid)>32||strlen(pass)>63||strlen(pass)<8){Serial.println("Check network name and passphrase lengths.");return;}
    WiFi.begin(ssid,pass);
    Serial.println("Connecting. Credentials remain in RAM only.");
}
void setup(){
    Serial.begin(115200);
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    sntp_set_time_sync_notification_cb(updated);
#ifdef LOCAL_NETWORK
    configTzTime(CLOCK_TIMEZONE,"pool.ntp.org","time.cloudflare.com");
    WiFi.begin(CLOCK_SSID,CLOCK_PASSWORD);
#if defined(CLOCK_ARM_GPIO4) && CLOCK_ARM_GPIO4
    pinMode(4,INPUT_PULLUP);
    armed=digitalRead(4)==LOW;
    Serial.println("GPIO4 grounded or USB ARM enables time output.");
#endif
#else
    configTzTime(CLOCK_TZ,"pool.ntp.org","time.cloudflare.com");
#endif
    Serial.println("LAM01 time only. Send JOIN ssid<TAB>password then ARM.");
}
void loop(){
    while(Serial.available()){
        int c=Serial.read();
        if(c=='\r')continue;
        if(c=='\n'){
            if(!overflow){line[used]=0;provision();}
            else Serial.println("Command too long.");
            memset(line,0,sizeof line);used=0;overflow=false;
        }else if(used<sizeof(line)-1)line[used++]=c;
        else overflow=true;
    }
    if(synced){
        synced=false;sent=false;hasSync=true;
        Serial.println("SNTP synchronized.");
    }
    if(armed&&hasSync&&WiFi.status()==WL_CONNECTED&&((!sent&&!retry)||(uint32_t)(millis()-lastSent)>=(retry?5000u:3600000u))){
        time_t now=time(nullptr);
        struct tm local;
        localtime_r(&now,&local);
        uint8_t bytes[20];
        unsigned len=clockPacket(local,bytes);
        if(len){
            Serial1.begin(9600,SERIAL_8N1,-1,CLOCK_TX);
            delay(10);
            sent=writeClock(Serial1,bytes,len,[]{pinMode(CLOCK_TX,INPUT);});
            retry=!sent;
            lastSent=millis();
            Serial.println(sent?"RTC update transmitted.":"Short RTC write. Retrying in 5 s.");
        }
    }
    delay(20);
}
