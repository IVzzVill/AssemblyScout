/* Prueba reducida: tres servos, dos motores y encoders, sin IMU ni sensores. */
#include <Arduino.h>

constexpr uint8_t MOTOR_RIGHT_PWM = 25, MOTOR_RIGHT_DIR = 26;
constexpr uint8_t MOTOR_LEFT_PWM = 27, MOTOR_LEFT_DIR = 14;
constexpr uint8_t ENCODER_LEFT_A = 34, ENCODER_LEFT_B = 35;
constexpr uint8_t ENCODER_RIGHT_A = 32, ENCODER_RIGHT_B = 33;
constexpr uint8_t TURRET_PIN = 16, SHOULDER_PIN = 17, ELBOW_PIN = 5;
constexpr uint8_t TURRET_CHANNEL = 2, SHOULDER_CHANNEL = 3, ELBOW_CHANNEL = 4;
constexpr uint32_t SERVO_HZ = 50;
constexpr uint8_t SERVO_BITS = 16;
constexpr uint16_t SERVO_MIN_US = 600, SERVO_MAX_US = 2400;
constexpr float WHEEL_TRACK_M = 0.190f, MAX_WHEEL_MPS = 0.20f;
constexpr unsigned long COMMAND_TIMEOUT_MS = 500;

char serialLine[192];
size_t serialLength = 0;
unsigned long lastDriveCommandMs = 0;
unsigned long lastTelemetryMs = 0;
volatile long leftTicks = 0;
volatile long rightTicks = 0;

void IRAM_ATTR onLeftEncoder() {
  leftTicks += digitalRead(ENCODER_LEFT_A) == digitalRead(ENCODER_LEFT_B) ? 1 : -1;
}

void IRAM_ATTR onRightEncoder() {
  rightTicks += digitalRead(ENCODER_RIGHT_A) == digitalRead(ENCODER_RIGHT_B) ? 1 : -1;
}

void attachServo(uint8_t pin, uint8_t channel) {
  ledcAttachChannel(pin, SERVO_HZ, SERVO_BITS, channel);
}

void writeServoPulse(uint8_t pin, uint16_t pulseUs) {
  const uint32_t duty = (static_cast<uint32_t>(pulseUs) * 65535UL) / 20000UL;
  ledcWrite(pin, duty);
}

void setServo(uint8_t pin, float degrees) {
  const float safe = constrain(degrees, 20.0f, 160.0f);
  const uint16_t pulse = SERVO_MIN_US + static_cast<uint16_t>(
      (safe / 180.0f) * (SERVO_MAX_US - SERVO_MIN_US));
  writeServoPulse(pin, pulse);
}

void stopMotors() {
  ledcWrite(MOTOR_LEFT_PWM, 0);
  ledcWrite(MOTOR_RIGHT_PWM, 0);
}

void setMotor(uint8_t pwmPin, uint8_t dirPin, float speedMps) {
  const float limited = constrain(speedMps, -MAX_WHEEL_MPS, MAX_WHEEL_MPS);
  const uint8_t duty = static_cast<uint8_t>(255.0f * fabsf(limited) / MAX_WHEEL_MPS);
  digitalWrite(dirPin, limited >= 0.0f ? HIGH : LOW);
  ledcWrite(pwmPin, duty);
}

bool numberAfter(const char *line, const char *key, float &result) {
  const char *value = strstr(line, key);
  if (value == nullptr) return false;
  value = strchr(value, ':');
  if (value == nullptr) return false;
  char *end = nullptr;
  result = strtof(value + 1, &end);
  return end != value + 1 && isfinite(result);
}

void processCommand(const char *line) {
  if (strstr(line, "\"type\":\"arm_position\"") != nullptr) {
    float degrees = 90.0f;
    if (!numberAfter(line, "\"degrees\"", degrees)) return;
    if (strstr(line, "\"joint\":\"turret\"") != nullptr) setServo(TURRET_PIN, degrees);
    else if (strstr(line, "\"joint\":\"shoulder\"") != nullptr) setServo(SHOULDER_PIN, degrees);
    else if (strstr(line, "\"joint\":\"elbow\"") != nullptr) setServo(ELBOW_PIN, degrees);
    return;
  }

  if (strstr(line, "\"type\":\"cmd_vel\"") != nullptr) {
    float linear = 0.0f, angular = 0.0f;
    if (!numberAfter(line, "\"linear_mps\"", linear) ||
        !numberAfter(line, "\"angular_radps\"", angular)) return;
    setMotor(MOTOR_LEFT_PWM, MOTOR_LEFT_DIR, linear - angular * WHEEL_TRACK_M * 0.5f);
    setMotor(MOTOR_RIGHT_PWM, MOTOR_RIGHT_DIR, linear + angular * WHEEL_TRACK_M * 0.5f);
    lastDriveCommandMs = millis();
  }
}

void publishState() {
  noInterrupts();
  const long left = leftTicks;
  const long right = rightTicks;
  interrupts();
  Serial.print("{\"type\":\"state\",\"left_ticks\":");
  Serial.print(left);
  Serial.print(",\"right_ticks\":");
  Serial.print(right);
  Serial.println("}");
}

void setup() {
  Serial.begin(115200);
  pinMode(MOTOR_LEFT_DIR, OUTPUT);
  pinMode(MOTOR_RIGHT_DIR, OUTPUT);
  // GPIO34/35 requieren pull-up externo; GPIO32/33 pueden usar el interno.
  pinMode(ENCODER_LEFT_A, INPUT);
  pinMode(ENCODER_LEFT_B, INPUT);
  pinMode(ENCODER_RIGHT_A, INPUT_PULLUP);
  pinMode(ENCODER_RIGHT_B, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(ENCODER_LEFT_A), onLeftEncoder, CHANGE);
  attachInterrupt(digitalPinToInterrupt(ENCODER_RIGHT_A), onRightEncoder, CHANGE);
  ledcAttachChannel(MOTOR_LEFT_PWM, 20000, 8, 14);
  ledcAttachChannel(MOTOR_RIGHT_PWM, 20000, 8, 15);
  attachServo(TURRET_PIN, TURRET_CHANNEL);
  attachServo(SHOULDER_PIN, SHOULDER_CHANNEL);
  attachServo(ELBOW_PIN, ELBOW_CHANNEL);
  setServo(TURRET_PIN, 90.0f);
  setServo(SHOULDER_PIN, 90.0f);
  setServo(ELBOW_PIN, 90.0f);
  stopMotors();
  lastDriveCommandMs = millis();
}

void loop() {
  while (Serial.available()) {
    const char incoming = static_cast<char>(Serial.read());
    if (incoming == '\n') {
      serialLine[serialLength] = '\0';
      processCommand(serialLine);
      serialLength = 0;
    } else if (incoming != '\r' && serialLength < sizeof(serialLine) - 1) {
      serialLine[serialLength++] = incoming;
    } else if (serialLength >= sizeof(serialLine) - 1) {
      serialLength = 0;
    }
  }
  if (millis() - lastDriveCommandMs > COMMAND_TIMEOUT_MS) stopMotors();
  if (millis() - lastTelemetryMs >= 100) {
    publishState();
    lastTelemetryMs = millis();
  }
}
