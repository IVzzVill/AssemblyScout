/* Diagnóstico seguro de los tres VL53L0X de AssemblyScout.
 * No recibe órdenes ni activa motores: PWM1/PWM2 se fijan en cero.
 */
#include <Arduino.h>
#include <Wire.h>
#include <VL53L0X.h>

constexpr uint8_t I2C_SDA = 21;
constexpr uint8_t I2C_SCL = 22;
constexpr uint8_t XSHUT_FRONT = 18;
constexpr uint8_t XSHUT_LEFT = 19;
constexpr uint8_t XSHUT_RIGHT = 23;
constexpr uint8_t MOTOR_LEFT_PWM = 27;
constexpr uint8_t MOTOR_LEFT_DIR = 14;
constexpr uint8_t MOTOR_RIGHT_PWM = 25;
constexpr uint8_t MOTOR_RIGHT_DIR = 26;

VL53L0X frontSensor, leftSensor, rightSensor;
bool frontReady = false, leftReady = false, rightReady = false;

bool startSensor(VL53L0X &sensor, uint8_t xshutPin, uint8_t address) {
  digitalWrite(xshutPin, HIGH);
  delay(15);
  if (!sensor.init()) return false;
  sensor.setAddress(address);
  sensor.setTimeout(80);
  sensor.startContinuous(50);
  return true;
}

int distanceMm(VL53L0X &sensor, bool ready) {
  if (!ready) return -1;
  const uint16_t millimeters = sensor.readRangeContinuousMillimeters();
  if (sensor.timeoutOccurred() || millimeters == 65535) return -1;
  return millimeters;
}

void printValue(int value) {
  if (value < 0) Serial.print("null");
  else Serial.print(value);
}

void setup() {
  Serial.begin(115200);
  for (uint8_t pin : {MOTOR_LEFT_PWM, MOTOR_LEFT_DIR, MOTOR_RIGHT_PWM, MOTOR_RIGHT_DIR}) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
  Wire.begin(I2C_SDA, I2C_SCL);
  for (uint8_t pin : {XSHUT_FRONT, XSHUT_LEFT, XSHUT_RIGHT}) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
  delay(30);
  frontReady = startSensor(frontSensor, XSHUT_FRONT, 0x30);
  leftReady = startSensor(leftSensor, XSHUT_LEFT, 0x31);
  rightReady = startSensor(rightSensor, XSHUT_RIGHT, 0x32);
}

void loop() {
  Serial.print("{\"front_ready\":"); Serial.print(frontReady ? "true" : "false");
  Serial.print(",\"left_ready\":"); Serial.print(leftReady ? "true" : "false");
  Serial.print(",\"right_ready\":"); Serial.print(rightReady ? "true" : "false");
  Serial.print(",\"front_mm\":"); printValue(distanceMm(frontSensor, frontReady));
  Serial.print(",\"left_mm\":"); printValue(distanceMm(leftSensor, leftReady));
  Serial.print(",\"right_mm\":"); printValue(distanceMm(rightSensor, rightReady));
  Serial.println("}");
  delay(500);
}
