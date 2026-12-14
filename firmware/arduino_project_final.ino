#include <OneWire.h>
#include <DallasTemperature.h>
#include <SoftwareSerial.h>

// --- Final Arduino Uno Pin Configuration ---
#define DS18B20_PIN  2    // DS18B20 Yellow wire (+ 4.7k pull-up to 5V)
#define TRIG_PIN     3    // HC-SR04 Trig
#define ECHO_PIN     4    // HC-SR04 Echo
#define TURB_PIN     A0   // Turbidity Sensor v1.1 (A pin)
#define TDS_PIN      A1   // Keyestudio TDS V1.0 (A pin)
#define PH_PIN       A2   // PH-4502C (Po pin)
#define ESP_RX_PIN   10   // Unused (SoftwareSerial dummy RX)
#define ESP_TX_PIN   11   // Sends to ESP32 IO13 via 1k/2k voltage divider

// --- Calibration Constants (tune later with buffer solutions) ---
const float VREF          = 5.0;   // Arduino Uno 5V reference
const float PH_NEUTRAL_V  = 2.50;  // PH-4502C voltage at pH 7.00
const float PH_SLOPE      = 0.18;  // Volts per pH unit (approx)

OneWire oneWire(DS18B20_PIN);
DallasTemperature ds18b20(&oneWire);
SoftwareSerial espLink(ESP_RX_PIN, ESP_TX_PIN); // RX, TX

// Helper: average 10 analog readings for stable voltage
float readAvgVoltage(uint8_t pin) {
  analogRead(pin); // discard first read after switching ADC channel
  delay(2);
  long sum = 0;
  for (int i = 0; i < 10; i++) {
    sum += analogRead(pin);
    delay(5);
  }
  return (sum / 10.0) * (VREF / 1023.0);
}

// Helper: read HC-SR04 distance in cm (-1 if no echo / not connected)
float readDistanceCm() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  unsigned long duration = pulseIn(ECHO_PIN, HIGH, 30000); // 30ms timeout
  if (duration == 0) return -1.0;
  return (duration * 0.0343) / 2.0;
}

void setup() {
  Serial.begin(9600);    // Arduino USB Serial Monitor
  espLink.begin(9600);   // UART link to ESP32-CAM IO13

  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);

  ds18b20.begin();

  Serial.println("=== AquaDoc Arduino Uno Sensor Node Ready ===");
}

void loop() {
  // 1. DS18B20 Water Temperature
  ds18b20.requestTemperatures();
  float tempC = ds18b20.getTempCByIndex(0);
  bool tempOk = (tempC > -50.0 && tempC < 85.0);

  // 2. HC-SR04 Water Level Distance (cm)
  float distCm = readDistanceCm();

  // 3. Turbidity (TSW-20M / Sensor v1.1)
  float turbV = readAvgVoltage(TURB_PIN);
  float turbNTU;
  if (turbV >= 4.2) {
    turbNTU = 0.0;
  } else if (turbV <= 2.5) {
    turbNTU = 3000.0;
  } else {
    turbNTU = -1120.4 * turbV * turbV + 5742.3 * turbV - 4352.9;
    if (turbNTU < 0) turbNTU = 0;
  }

  // 4. TDS (Keyestudio TDS V1.0 with temperature compensation)
  float tdsV = readAvgVoltage(TDS_PIN);
  float compTemp = tempOk ? tempC : 25.0; // fallback 25C if DS18B20 unplugged
  float compCoeff = 1.0 + 0.02 * (compTemp - 25.0);
  float compV = tdsV / compCoeff;
  float tdsPpm = (133.42 * compV * compV * compV
                - 255.86 * compV * compV
                + 857.39 * compV) * 0.5;
  if (tdsPpm < 0) tdsPpm = 0;

  // 5. pH (PH-4502C)
  float phV = readAvgVoltage(PH_PIN);
  float phVal = 7.0 + ((PH_NEUTRAL_V - phV) / PH_SLOPE);

  // --- Print readable debug summary to Arduino Serial Monitor ---
  Serial.print("Temp: ");
  if (tempOk) { Serial.print(tempC, 2); Serial.print(" C"); }
  else        { Serial.print("NOT_FOUND"); }

  Serial.print(" | Dist: ");
  if (distCm >= 0) { Serial.print(distCm, 1); Serial.print(" cm"); }
  else             { Serial.print("NO_ECHO"); }

  Serial.print(" | Turb: "); Serial.print(turbNTU, 0);
  Serial.print(" NTU ("); Serial.print(turbV, 2); Serial.print("V)");

  Serial.print(" | TDS: "); Serial.print(tdsPpm, 0);
  Serial.print(" ppm ("); Serial.print(tdsV, 2); Serial.print("V)");

  Serial.print(" | pH: "); Serial.print(phVal, 2);
  Serial.print(" ("); Serial.print(phV, 2); Serial.println("V)");

  // --- Send compact JSON line to ESP32-CAM on D11 (9600 baud) ---
  espLink.print("{\"temp\":");  espLink.print(tempOk ? tempC : -127.0, 2);
  espLink.print(",\"dist\":");  espLink.print(distCm, 1);
  espLink.print(",\"turbV\":"); espLink.print(turbV, 2);
  espLink.print(",\"ntu\":");   espLink.print(turbNTU, 1);
  espLink.print(",\"tds\":");   espLink.print(tdsPpm, 1);
  espLink.print(",\"ph\":");    espLink.print(phVal, 2);
  espLink.print(",\"phV\":");   espLink.print(phV, 2);
  espLink.println("}"); // newline triggers ESP32 upload cycle

  delay(2000);
}
