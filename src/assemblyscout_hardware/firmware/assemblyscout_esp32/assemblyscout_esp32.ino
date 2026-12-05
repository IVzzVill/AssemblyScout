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
#include "SparkFun_BMI270_Arduino_Library.h"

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

// Señales PWM para los tres MG995. La alimentación de los servos es externa.
// GPIO13 (P13) queda libre en el pinout físico y es salida PWM.
// Se usa para aislar la torreta de la antigua línea D16, que no mostró pulso.
constexpr uint8_t SERVO_TURRET = 16;
constexpr uint8_t SERVO_SHOULDER = 17;
constexpr uint8_t SERVO_ELBOW = 5;
constexpr float SERVO_MIN_DEG = 20.0f;
constexpr float TURRET_MIN_DEG = 10.0f;
constexpr float SERVO_MAX_DEG = 180.0f;
constexpr uint16_t SERVO_MIN_US = 600;
constexpr uint16_t SERVO_MAX_US = 2400;
constexpr float TURRET_NEUTRAL_DEG = 90.0f;
constexpr float SHOULDER_NEUTRAL_DEG = 120.0f;
constexpr float ELBOW_NEUTRAL_DEG = 180.0f;
constexpr float SERVO_SPEED_DEG_PER_SEC = 15.0f;
// Prueba temporal: habilita 1500 us en P13 incluso sin ROS. Desactivar tras
// comprobar la señal y antes de operar el brazo normalmente.
constexpr bool TURRET_OUTPUT_DIAGNOSTIC = false;
constexpr bool TURRET_PIN_DC_TEST = false;

// Ajustar después de medir el robot físico.
constexpr float WHEEL_TRACK_M = 0.190f;
constexpr float MAX_WHEEL_MPS = 0.20f;
constexpr unsigned long COMMAND_TIMEOUT_MS = 500;
constexpr unsigned long TELEMETRY_PERIOD_MS = 100;
// Corrección del montaje físico: avance positivo debe mover ambas ruedas hacia delante.
constexpr bool LEFT_MOTOR_REVERSED = true;
constexpr bool RIGHT_MOTOR_REVERSED = true;

volatile long leftTicks = 0;
volatile long rightTicks = 0;

VL53L0X frontSensor;
VL53L0X rightSensor;
bool frontSensorReady = false;
bool rightSensorReady = false;

// La BMI270 comparte el bus I2C con los sensores de distancia. Se prueban las
// dos direcciones que permite SDO/SA0 para que una diferencia de cableado no
// deje al robot sin telemetría. CS debe estar a 3.3 V para usar I2C.
BMI270 imu;
bool imuReady = false;

float turretTargetDeg = -1.0f;
float shoulderTargetDeg = -1.0f;
float elbowTargetDeg = -1.0f;
float turretCommandDeg = TURRET_NEUTRAL_DEG;
float shoulderCommandDeg = SHOULDER_NEUTRAL_DEG;
float elbowCommandDeg = ELBOW_NEUTRAL_DEG;
unsigned long lastServoUpdateMs = 0;

// Canales LEDC dedicados para los servos. Los motores usan 14 y 15.
constexpr uint8_t SERVO_TURRET_CHANNEL = 2;
constexpr uint8_t SERVO_SHOULDER_CHANNEL = 3;
constexpr uint8_t SERVO_ELBOW_CHANNEL = 4;
constexpr uint32_t SERVO_PWM_HZ = 50;
constexpr uint8_t SERVO_PWM_BITS = 16;
bool turretPwmAttached = false;
bool shoulderPwmAttached = false;
bool elbowPwmAttached = false;

char serialLine[192];
size_t serialLength = 0;
unsigned long lastCommandMs = 0;
unsigned long lastTelemetryMs = 0;
unsigned long lastTurretDiagnosticMs = 0;
bool turretDiagnosticHigh = false;

void IRAM_ATTR onLeftEncoder() {
  leftTicks += digitalRead(ENCODER_LEFT_A) == digitalRead(ENCODER_LEFT_B) ? 1 : -1;
}

void IRAM_ATTR onRightEncoder() {
  rightTicks += digitalRead(ENCODER_RIGHT_A) == digitalRead(ENCODER_RIGHT_B) ? 1 : -1;
}

void setupPwm(uint8_t pin, uint8_t channel) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  (void)channel;
  ledcAttachChannel(pin, 20000, 8, channel);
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

uint8_t servoChannelForPin(uint8_t pin) {
  if (pin == SERVO_TURRET) return SERVO_TURRET_CHANNEL;
  if (pin == SERVO_SHOULDER) return SERVO_SHOULDER_CHANNEL;
  return SERVO_ELBOW_CHANNEL;
}

bool &servoAttachedForPin(uint8_t pin) {
  if (pin == SERVO_TURRET) return turretPwmAttached;
  if (pin == SERVO_SHOULDER) return shoulderPwmAttached;
  return elbowPwmAttached;
}

void ensureServoPwm(uint8_t pin) {
  bool &attached = servoAttachedForPin(pin);
  if (attached) return;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttachChannel(pin, SERVO_PWM_HZ, SERVO_PWM_BITS, servoChannelForPin(pin));
#else
  ledcSetup(servoChannelForPin(pin), SERVO_PWM_HZ, SERVO_PWM_BITS);
  ledcAttachPin(pin, servoChannelForPin(pin));
#endif
  attached = true;
}

void writeServoPulseUs(uint8_t pin, uint16_t pulseUs) {
  ensureServoPwm(pin);
  const uint32_t duty = (static_cast<uint32_t>(pulseUs) * 65535UL) / 20000UL;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(pin, duty);
#else
  ledcWrite(servoChannelForPin(pin), duty);
#endif
}

void setServoDegrees(uint8_t pin, float degrees) {
  const float safeDegrees = constrain(degrees, pin == SERVO_TURRET ? TURRET_MIN_DEG : SERVO_MIN_DEG, SERVO_MAX_DEG);
  const float fraction = safeDegrees / 180.0f;
  const uint16_t pulseUs = SERVO_MIN_US + static_cast<uint16_t>(
      fraction * (SERVO_MAX_US - SERVO_MIN_US));
  writeServoPulseUs(pin, pulseUs);
}

void advanceServo(uint8_t pin, float &current, float target, float maxStep) {
  const float difference = target - current;
  if (fabsf(difference) < 0.001f) return;
  current += constrain(difference, -maxStep, maxStep);
  setServoDegrees(pin, current);
}

void updateServos() {
  if (TURRET_PIN_DC_TEST || TURRET_OUTPUT_DIAGNOSTIC) return;
  const unsigned long now = millis();
  const unsigned long elapsed = now - lastServoUpdateMs;
  if (elapsed < 20) return;
  lastServoUpdateMs = now;
  // Limitar el paso también ante demoras del bucle o del bus de sensores.
  const float maxStep = SERVO_SPEED_DEG_PER_SEC * min(elapsed, 100UL) / 1000.0f;
  advanceServo(SERVO_TURRET, turretCommandDeg, turretTargetDeg, maxStep);
  advanceServo(SERVO_SHOULDER, shoulderCommandDeg, shoulderTargetDeg, maxStep);
  advanceServo(SERVO_ELBOW, elbowCommandDeg, elbowTargetDeg, maxStep);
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
  if (strstr(line, "\"type\":\"arm_position\"") != nullptr) {
    float degrees = 0.0f;
    if (!readJsonFloat(line, "\"degrees\"", degrees)) return;
    if (strstr(line, "\"joint\":\"turret\"") != nullptr) {
      turretTargetDeg = constrain(degrees, TURRET_MIN_DEG, SERVO_MAX_DEG);
    } else if (strstr(line, "\"joint\":\"shoulder\"") != nullptr) {
      shoulderTargetDeg = constrain(degrees, SERVO_MIN_DEG, SERVO_MAX_DEG);
    } else if (strstr(line, "\"joint\":\"elbow\"") != nullptr) {
      elbowTargetDeg = constrain(degrees, SERVO_MIN_DEG, SERVO_MAX_DEG);
    }
    return;
  }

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
  // El VL53 izquierdo ya no forma parte del robot. Se mantiene apagado para
  // que una unidad defectuosa no bloquee el bus I2C compartido.
  digitalWrite(XSHUT_LEFT, LOW);
  rightSensorReady = startSensor(rightSensor, XSHUT_RIGHT, 0x32);
}

void setupImu() {
  imuReady = imu.beginI2C(BMI2_I2C_PRIM_ADDR, Wire) == BMI2_OK;
  if (!imuReady) {
    imuReady = imu.beginI2C(BMI2_I2C_SEC_ADDR, Wire) == BMI2_OK;
  }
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

void printImu() {
  if (!imuReady || imu.getSensorData() != BMI2_OK) {
    Serial.print("null");
    return;
  }
  Serial.print("{\"ax_g\":");
  Serial.print(imu.data.accelX, 4);
  Serial.print(",\"ay_g\":");
  Serial.print(imu.data.accelY, 4);
  Serial.print(",\"az_g\":");
  Serial.print(imu.data.accelZ, 4);
  Serial.print(",\"gx_dps\":");
  Serial.print(imu.data.gyroX, 3);
  Serial.print(",\"gy_dps\":");
  Serial.print(imu.data.gyroY, 3);
  Serial.print(",\"gz_dps\":");
  Serial.print(imu.data.gyroZ, 3);
  Serial.print("}");
}

void printServoTarget(float targetDegrees) {
  if (targetDegrees < 0.0f) Serial.print("null");
  else Serial.print(targetDegrees, 1);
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
  Serial.print("null");
  Serial.print(",\"right_m\":");
  printDistance(sensorDistance(rightSensor, rightSensorReady));
  Serial.print(",\"imu\":");
  printImu();
  Serial.print(",\"arm\":{\"turret_deg\":");
  printServoTarget(turretTargetDeg);
  Serial.print(",\"shoulder_deg\":");
  printServoTarget(shoulderTargetDeg);
  Serial.print(",\"elbow_deg\":");
  printServoTarget(elbowTargetDeg);
  Serial.print("}");
  Serial.println("}");
}

void setup() {
  Serial.begin(115200);
  pinMode(MOTOR_LEFT_DIR, OUTPUT);
  pinMode(MOTOR_RIGHT_DIR, OUTPUT);
  // Reservar canales altos para los motores. ESP32Servo usa los bajos
  // (0, 1, 2) a 50 Hz para los tres servos, sin competir con 20 kHz.
  setupPwm(MOTOR_LEFT_PWM, 14);
  setupPwm(MOTOR_RIGHT_PWM, 15);
  stopMotors();
  if (TURRET_PIN_DC_TEST) {
    // Prueba eléctrica: 3.3 V estables y medibles con multímetro. No es una
    // señal de servo y se ejecuta sólo con la fuente externa apagada.
    pinMode(SERVO_TURRET, OUTPUT);
    digitalWrite(SERVO_TURRET, HIGH);
  } else {
    // Al arrancar, lleva las tres articulaciones a una posición neutral.
    // Después pueden recibir nuevas posiciones por el protocolo ROS.
    setServoDegrees(SERVO_TURRET, TURRET_NEUTRAL_DEG);
    setServoDegrees(SERVO_SHOULDER, SHOULDER_NEUTRAL_DEG);
    setServoDegrees(SERVO_ELBOW, ELBOW_NEUTRAL_DEG);
    turretTargetDeg = TURRET_NEUTRAL_DEG;
    shoulderTargetDeg = SHOULDER_NEUTRAL_DEG;
    elbowTargetDeg = ELBOW_NEUTRAL_DEG;
    if (TURRET_OUTPUT_DIAGNOSTIC) {
      writeServoPulseUs(SERVO_TURRET, 1400);
      lastTurretDiagnosticMs = millis();
    }
  }

  // GPIO34 y 35 no tienen pull-up interno: los encoders necesitan su pull-up externo.
  pinMode(ENCODER_LEFT_A, INPUT);
  pinMode(ENCODER_LEFT_B, INPUT);
  pinMode(ENCODER_RIGHT_A, INPUT_PULLUP);
  pinMode(ENCODER_RIGHT_B, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(ENCODER_LEFT_A), onLeftEncoder, CHANGE);
  attachInterrupt(digitalPinToInterrupt(ENCODER_RIGHT_A), onRightEncoder, CHANGE);

  Wire.begin(I2C_SDA, I2C_SCL);
  setupSensors();
  setupImu();
  lastCommandMs = millis();
  lastServoUpdateMs = millis();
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

  // Prueba visible y acotada: alterna unos grados alrededor del centro cada
  // tres segundos, aun sin ROS. Sólo se usa durante el diagnóstico.
  if (TURRET_OUTPUT_DIAGNOSTIC && !TURRET_PIN_DC_TEST &&
      millis() - lastTurretDiagnosticMs >= 3000) {
    turretDiagnosticHigh = !turretDiagnosticHigh;
    writeServoPulseUs(SERVO_TURRET, turretDiagnosticHigh ? 1600 : 1400);
    lastTurretDiagnosticMs = millis();
  }

  updateServos();
  if (millis() - lastCommandMs > COMMAND_TIMEOUT_MS) stopMotors();
  if (millis() - lastTelemetryMs >= TELEMETRY_PERIOD_MS) {
    publishState();
    lastTelemetryMs = millis();
  }
}
