/*
 * Controlador físico de AssemblyScout para ESP32 DevKit V1.
 *
 * Recibe una línea JSON desde la Raspberry Pi, por ejemplo:
 * {"type":"cmd_vel","linear_mps":0.1,"angular_radps":0.0,"sequence":7}
 *
 * Envía telemetría JSON a 115200 baudios. El puente ROS de la Raspberry
 * (esp32_bridge.py) valida este mismo contrato.
 *
 * Antes de energizar motores: confirmar cableado, sentido de cada rueda y
 * WHEEL_TRACK_M. El watchdog deja ambos PWM en cero si no recibe una orden
 * reciente. El primer ensayo debe hacerse con las ruedas elevadas.
 */

#include <Arduino.h>
#include <Wire.h>
#include <VL53L0X.h>

// Mapa eléctrico confirmado con el equipo.
constexpr uint8_t ENCODER_LEFT_A = 34;
constexpr uint8_t ENCODER_LEFT_B = 35;
constexpr uint8_t ENCODER_RIGHT_A = 32;
constexpr uint8_t ENCODER_RIGHT_B = 33;

constexpr uint8_t MOTOR_RIGHT_PWM = 25;  // PWM2 Cytron
constexpr uint8_t MOTOR_RIGHT_DIR = 26;  // DIR2 Cytron
constexpr uint8_t MOTOR_LEFT_PWM = 27;   // PWM1 Cytron
constexpr uint8_t MOTOR_LEFT_DIR = 14;   // DIR1 Cytron

constexpr uint8_t XSHUT_RIGHT = 23;
constexpr uint8_t XSHUT_LEFT = 19;
constexpr uint8_t XSHUT_FRONT = 18;      // sensor central/frontal
constexpr uint8_t I2C_SDA = 21;
constexpr uint8_t I2C_SCL = 22;

// Ajustar después de medir el robot físico.
constexpr float WHEEL_TRACK_M = 0.190f;
constexpr float MAX_WHEEL_MPS = 0.20f;
constexpr unsigned long COMMAND_TIMEOUT_MS = 500;
constexpr unsigned long TELEMETRY_PERIOD_MS = 100;
constexpr bool LEFT_MOTOR_REVERSED = false;
constexpr bool RIGHT_MOTOR_REVERSED = false;

volatile long leftTicks = 0;
volatile long rightTicks = 0;

VL53L0X frontSensor;
VL53L0X leftSensor;
VL53L0X rightSensor;
bool frontSensorReady = false;
bool leftSensorReady = false;
bool rightSensorReady = false;

char serialLine[192];
size_t serialLength = 0;
unsigned long lastCommandMs = 0;
unsigned long lastTelemetryMs = 0;

void IRAM_ATTR onLeftEncoder() {
  leftTicks += digitalRead(ENCODER_LEFT_A) == digitalRead(ENCODER_LEFT_B) ? 1 : -1;
}

void IRAM_ATTR onRightEncoder() {
  rightTicks += digitalRead(ENCODER_RIGHT_A) == digitalRead(ENCODER_RIGHT_B) ? 1 : -1;
}

void setupPwm(uint8_t pin, uint8_t channel) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  (void)channel;
  ledcAttach(pin, 20000, 8);
#else
  ledcSetup(channel, 20000, 8);
  ledcAttachPin(pin, channel);
#endif
}

void writePwm(uint8_t pin, uint8_t channel, uint8_t value) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  (void)channel;
  ledcWrite(pin, value);
#else
  ledcWrite(channel, value);
#endif
}

void setMotor(uint8_t pwmPin, uint8_t dirPin, uint8_t channel, float speedMps, bool reversed) {
  float limited = constrain(speedMps, -MAX_WHEEL_MPS, MAX_WHEEL_MPS);
  if (reversed) limited = -limited;
  const bool forward = limited >= 0.0f;
  const uint8_t duty = static_cast<uint8_t>(255.0f * fabsf(limited) / MAX_WHEEL_MPS);
  digitalWrite(dirPin, forward ? HIGH : LOW);
  writePwm(pwmPin, channel, duty);
}

void stopMotors() {
  writePwm(MOTOR_LEFT_PWM, 0, 0);
  writePwm(MOTOR_RIGHT_PWM, 1, 0);
}

bool readJsonFloat(const char *line, const char *key, float &result) {
  const char *value = strstr(line, key);
  if (value == nullptr) return false;
  value = strchr(value, ':');
  if (value == nullptr) return false;
  char *end = nullptr;
  result = strtof(value + 1, &end);
  return end != value + 1 && isfinite(result);
}

void processCommand(const char *line) {
  // command_line() de protocol.py no agrega espacios: validamos ese contrato.
  if (strstr(line, "\"type\":\"cmd_vel\"") == nullptr) return;

  float linear = 0.0f;
  float angular = 0.0f;
  if (!readJsonFloat(line, "\"linear_mps\"", linear) ||
      !readJsonFloat(line, "\"angular_radps\"", angular)) {
    return;
  }

  const float leftMps = linear - angular * WHEEL_TRACK_M * 0.5f;
  const float rightMps = linear + angular * WHEEL_TRACK_M * 0.5f;
  setMotor(MOTOR_LEFT_PWM, MOTOR_LEFT_DIR, 0, leftMps, LEFT_MOTOR_REVERSED);
  setMotor(MOTOR_RIGHT_PWM, MOTOR_RIGHT_DIR, 1, rightMps, RIGHT_MOTOR_REVERSED);
  lastCommandMs = millis();
}

bool startSensor(VL53L0X &sensor, uint8_t xshutPin, uint8_t address) {
  digitalWrite(xshutPin, HIGH);
  delay(10);
  if (!sensor.init()) return false;
  sensor.setAddress(address);
  sensor.setTimeout(50);
  sensor.startContinuous(50);
  return true;
}

void setupSensors() {
  for (uint8_t pin : {XSHUT_FRONT, XSHUT_LEFT, XSHUT_RIGHT}) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
  delay(20);
  frontSensorReady = startSensor(frontSensor, XSHUT_FRONT, 0x30);
  leftSensorReady = startSensor(leftSensor, XSHUT_LEFT, 0x31);
  rightSensorReady = startSensor(rightSensor, XSHUT_RIGHT, 0x32);
}

float sensorDistance(VL53L0X &sensor, bool ready) {
  if (!ready) return -1.0f;
  const uint16_t millimeters = sensor.readRangeContinuousMillimeters();
  // La librería representa lectura inválida/sin eco como 65535 mm.
  // Nunca debe convertirse a una distancia física para ROS.
  if (sensor.timeoutOccurred() || millimeters == 65535) return -1.0f;
  return millimeters / 1000.0f;
}

void printDistance(float meters) {
  if (meters < 0.0f) Serial.print("null");
  else Serial.print(meters, 3);
}

void publishState() {
  noInterrupts();
  const long currentLeftTicks = leftTicks;
  const long currentRightTicks = rightTicks;
  interrupts();

  Serial.print("{\"type\":\"state\",\"left_ticks\":");
  Serial.print(currentLeftTicks);
  Serial.print(",\"right_ticks\":");
  Serial.print(currentRightTicks);
  Serial.print(",\"front_m\":");
  printDistance(sensorDistance(frontSensor, frontSensorReady));
  Serial.print(",\"left_m\":");
  printDistance(sensorDistance(leftSensor, leftSensorReady));
  Serial.print(",\"right_m\":");
  printDistance(sensorDistance(rightSensor, rightSensorReady));
  Serial.println("}");
}

void setup() {
  Serial.begin(115200);
  pinMode(MOTOR_LEFT_DIR, OUTPUT);
  pinMode(MOTOR_RIGHT_DIR, OUTPUT);
  setupPwm(MOTOR_LEFT_PWM, 0);
  setupPwm(MOTOR_RIGHT_PWM, 1);
  stopMotors();

  // GPIO34 y 35 no tienen pull-up interno: los encoders necesitan su pull-up externo.
  pinMode(ENCODER_LEFT_A, INPUT);
  pinMode(ENCODER_LEFT_B, INPUT);
  pinMode(ENCODER_RIGHT_A, INPUT_PULLUP);
  pinMode(ENCODER_RIGHT_B, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(ENCODER_LEFT_A), onLeftEncoder, CHANGE);
  attachInterrupt(digitalPinToInterrupt(ENCODER_RIGHT_A), onRightEncoder, CHANGE);

  Wire.begin(I2C_SDA, I2C_SCL);
  setupSensors();
  lastCommandMs = millis();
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

  if (millis() - lastCommandMs > COMMAND_TIMEOUT_MS) stopMotors();
  if (millis() - lastTelemetryMs >= TELEMETRY_PERIOD_MS) {
    publishState();
    lastTelemetryMs = millis();
  }
}
