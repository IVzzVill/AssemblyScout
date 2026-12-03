/*
 * Prueba autónoma de posición para los tres servos del brazo.
 * Sin ROS, sensores ni motores. Alimenta los servos con 6 V externos y
 * comparte su GND con el GND del ESP32.
 */
#include <Arduino.h>

constexpr uint8_t TURRET_PIN = 16;
constexpr uint8_t SHOULDER_PIN = 17;
constexpr uint8_t ELBOW_PIN = 5;

constexpr uint8_t TURRET_CHANNEL = 2;
constexpr uint8_t SHOULDER_CHANNEL = 3;
constexpr uint8_t ELBOW_CHANNEL = 4;
constexpr uint32_t SERVO_HZ = 50;
constexpr uint8_t PWM_BITS = 16;
constexpr uint16_t CENTER_US = 1500;

void attachServo(uint8_t pin, uint8_t channel) {
  ledcAttachChannel(pin, SERVO_HZ, PWM_BITS, channel);
}

void writePulse(uint8_t pin, uint16_t pulseUs) {
  const uint32_t duty = (static_cast<uint32_t>(pulseUs) * 65535UL) / 20000UL;
  ledcWrite(pin, duty);
}

void setup() {
  attachServo(TURRET_PIN, TURRET_CHANNEL);
  attachServo(SHOULDER_PIN, SHOULDER_CHANNEL);
  attachServo(ELBOW_PIN, ELBOW_CHANNEL);

  writePulse(TURRET_PIN, CENTER_US);
  writePulse(SHOULDER_PIN, CENTER_US);
  writePulse(ELBOW_PIN, CENTER_US);
}

void loop() {
  // Mantiene los tres servos en su posición central.
}
