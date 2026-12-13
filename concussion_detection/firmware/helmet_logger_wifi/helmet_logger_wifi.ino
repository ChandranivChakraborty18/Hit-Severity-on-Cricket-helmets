// helmet_logger_wifi.ino  -  ESP32 + MPU6050 helmet hit logger (beginner version)
//
// What it does:
//   1. Reads the sensor 1000 times per second (once every millisecond).
//   2. Always remembers the last 20 readings (the last 20 ms).
//   3. When the shock goes above TRIGGER_G, it records 100 more readings.
//   4. It sends the 120 readings to the laptop between HIT_START and HIT_END.
//
// Wiring:  MPU6050 VCC -> 3V3 | GND -> GND | SDA -> GPIO 21 | SCL -> GPIO 22

#include <Wire.h>    // talks to the sensor
#include <WiFi.h>    // makes the Wi-Fi network

// ---------- Settings you can change ----------
const float TRIGGER_G = 2.0;               // a hit starts when the shock goes above this (rest is about 1 g)
const int PRE_SAMPLES = 20;                // readings kept from BEFORE the hit
const int POST_SAMPLES = 100;              // readings recorded AFTER the hit starts
const unsigned long LOCKOUT_MS = 2500;     // wait after a hit, so the bounce is not counted again
const char* WIFI_NAME = "helmet-esp32";    // the Wi-Fi name your laptop will see (const char* = a piece of text)
const char* WIFI_PASS = "helmet1234";      // the Wi-Fi password (at least 8 characters)
// ---------------------------------------------

const int TOTAL = PRE_SAMPLES + POST_SAMPLES;   // 120 readings per hit. Same number as SAMPLES_PER_HIT in collect_data.py
const int MPU_ADDRESS = 0x68;                   // the address of the sensor
const float ACC_SCALE = 2048.0;                 // sensor number -> g       (at the +-16 g range)
const float GYRO_SCALE = 16.4;                  // sensor number -> deg/s   (at the +-2000 deg/s range)

// One sample = 6 numbers:  [0] = ax   [1] = ay   [2] = az   [3] = gx   [4] = gy   [5] = gz
int16_t preSamples[PRE_SAMPLES][6];    // the last 20 readings before now
int16_t hitSamples[TOTAL][6];          // the 120 readings of one hit
int preCount = 0;                      // how many readings are stored in preSamples

unsigned long nextTick = 0;            // the time (in microseconds) when the next reading is due
unsigned long lastLaptopCheck = 0;     // the last time we looked for the laptop

WiFiServer server(5000);               // the laptop connects to port 5000
WiFiClient laptop;                     // the connection to the laptop


// Writes one number into one register of the sensor
void writeRegister(int reg, int value) {
  Wire.beginTransmission(MPU_ADDRESS);
  Wire.write(reg);
  Wire.write(value);
  Wire.endTransmission();
}

// The sensor sends each number as 2 bytes. This joins them into one number.
int16_t readTwoBytes() {
  int high = Wire.read();
  int low = Wire.read();
  return (int16_t)((high << 8) | low);   // (int16_t) turns 0..65535 into -32768..32767
}

// Reads ax, ay, az, gx, gy, gz from the sensor into the 6 slots of "sample".
// Returns true if it worked.
bool readSample(int16_t sample[6]) {
  Wire.beginTransmission(MPU_ADDRESS);
  Wire.write(0x3B);                                  // 0x3B is where the data starts
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU_ADDRESS, 14, 1) != 14) return false;   // ask for 14 bytes
  sample[0] = readTwoBytes();    // ax
  sample[1] = readTwoBytes();    // ay
  sample[2] = readTwoBytes();    // az
  readTwoBytes();                // temperature (we do not use it)
  sample[3] = readTwoBytes();    // gx
  sample[4] = readTwoBytes();    // gy
  sample[5] = readTwoBytes();    // gz
  return true;
}

// Total shock in g (x, y and z joined into one number)
float totalG(int16_t sample[6]) {
  float x = sample[0] / ACC_SCALE;
  float y = sample[1] / ACC_SCALE;
  float z = sample[2] / ACC_SCALE;
  return sqrt(x * x + y * y + z * z);
}

// Copies the 6 numbers of one sample into another
void copySample(int16_t from[6], int16_t to[6]) {
  for (int i = 0; i < 6; i++) {
    to[i] = from[i];
  }
}

// Waits until exactly 1 millisecond has passed since the last reading
void waitForNextMillisecond() {
  if ((long)(micros() - nextTick) > 5000) {
    nextTick = micros();                         // we are late, so restart the clock
  }
  while ((long)(micros() - nextTick) < 0) {
    // do nothing, just wait
  }
  nextTick = nextTick + 1000;
}

// Every half second: if no laptop is connected, check if one wants to connect
void checkForLaptop() {
  if (millis() - lastLaptopCheck < 500) return;
  lastLaptopCheck = millis();

  if (laptop && laptop.connected()) return;      // a laptop is already connected

  WiFiClient newLaptop = server.available();
  if (newLaptop) {
    laptop = newLaptop;
    laptop.setNoDelay(true);                     // send every line immediately
  }
}

// Sends one line of text to the laptop (Wi-Fi), or to the USB cable if no laptop is connected
void sendLine(String text) {
  if (laptop && laptop.connected()) {
    laptop.println(text);
  } else {
    Serial.println(text);
  }
}

// Sends the whole hit: HIT_START, 120 lines, HIT_END
void sendHit() {
  sendLine("HIT_START");
  for (int i = 0; i < TOTAL; i++) {
    String line = String(i - PRE_SAMPLES);                        // time in ms: -20 ... 99
    line = line + "," + String(hitSamples[i][0] / ACC_SCALE, 3);  // ax in g
    line = line + "," + String(hitSamples[i][1] / ACC_SCALE, 3);  // ay in g
    line = line + "," + String(hitSamples[i][2] / ACC_SCALE, 3);  // az in g
    line = line + "," + String(hitSamples[i][3] / GYRO_SCALE, 1); // gx in deg/s
    line = line + "," + String(hitSamples[i][4] / GYRO_SCALE, 1); // gy in deg/s
    line = line + "," + String(hitSamples[i][5] / GYRO_SCALE, 1); // gz in deg/s
    sendLine(line);
  }
  sendLine("HIT_END");
}

// Keeps the last 20 readings. The oldest one is at the top, the newest at the bottom.
void rememberSample(int16_t sample[6]) {
  if (preCount < PRE_SAMPLES) {
    copySample(sample, preSamples[preCount]);        // the list is not full yet, add at the end
    preCount = preCount + 1;
  } else {
    for (int i = 0; i < PRE_SAMPLES - 1; i++) {
      copySample(preSamples[i + 1], preSamples[i]);  // move everything up by one place
    }
    copySample(sample, preSamples[PRE_SAMPLES - 1]); // put the newest at the end
  }
}

// Fills hitSamples: 20 readings from before + the trigger reading + 99 readings after
void recordHit(int16_t triggerSample[6]) {
  for (int i = 0; i < PRE_SAMPLES; i++) {
    copySample(preSamples[i], hitSamples[i]);
  }
  copySample(triggerSample, hitSamples[PRE_SAMPLES]);

  for (int i = PRE_SAMPLES + 1; i < TOTAL; i++) {
    waitForNextMillisecond();
    if (!readSample(hitSamples[i])) {
      copySample(hitSamples[i - 1], hitSamples[i]);  // reading failed, repeat the last one
    }
  }
}


void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22);          // SDA = pin 21, SCL = pin 22
  Wire.setClock(400000);       // fast I2C speed
  delay(100);

  writeRegister(0x6B, 0x00);   // wake the sensor up
  writeRegister(0x19, 0x07);   // 1000 readings per second
  writeRegister(0x1A, 0x00);   // no smoothing filter (we want the sharp hit)
  writeRegister(0x1B, 0x18);   // rotation range +-2000 deg/s
  writeRegister(0x1C, 0x18);   // shock range +-16 g

  // Ask the sensor "who are you?" (register 0x75)
  Wire.beginTransmission(MPU_ADDRESS);
  Wire.write(0x75);
  Wire.endTransmission(false);
  Wire.requestFrom(MPU_ADDRESS, 1, 1);
  int who = Wire.read();
  Serial.print("WHO_AM_I = 0x");
  Serial.println(who, HEX);    // good: 0x68.  Bad: FFFFFFFF (check the wires)

  WiFi.mode(WIFI_AP);                  // the ESP32 makes its own Wi-Fi network
  WiFi.softAP(WIFI_NAME, WIFI_PASS);
  server.begin();
  Serial.print("Wi-Fi name: ");
  Serial.println(WIFI_NAME);
  Serial.print("Helmet address: ");
  Serial.println(WiFi.softAPIP());     // normally 192.168.4.1

  Serial.println("READY");
  nextTick = micros() + 1000;
}

void loop() {
  waitForNextMillisecond();
  checkForLaptop();

  int16_t sample[6];
  if (!readSample(sample)) return;     // reading failed, try again next millisecond

  // Is this a hit? (we need 20 stored readings and the shock must be above the trigger)
  if (preCount >= PRE_SAMPLES && totalG(sample) > TRIGGER_G) {
    recordHit(sample);
    sendHit();
    delay(LOCKOUT_MS);                 // wait, so the bounce is not counted as a new hit
    preCount = 0;                      // start remembering from zero again
    nextTick = micros() + 1000;
    return;
  }

  rememberSample(sample);              // no hit, just remember this reading
}
