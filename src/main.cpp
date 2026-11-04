#include <Arduino.h>
#include "hal/mux.h"
#include "hal/at21cs01.h"
#include "hal/adc.h"
#include "hal/buttons.h"
#include "hal/sk6812.h"
#include "test/dut_detector.h"
#include "test/test_runner.h"
#include "adapter/eeprom_manager.h"
#include "app/host_protocol.h"
#include "app/state_machine.h"

// Internal linkage — the names (mux, adc, ...) must not leak to the link
// stage where Arduino core/library symbols could collide with them.
// setup()/loop() stay outside: the Arduino core references them by name.
namespace {
MuxController    mux;
AT21CS01Driver   eeprom;
AdcDriver        adc;
Buttons          buttons;
SK6812Controller leds;
HostProtocol     hostProtocol;

EepromManager    eepromMgr(eeprom);
DutDetector      dutDetector(mux, adc);
TestRunner       testRunner(mux, adc, dutDetector);
StateMachine     stateMachine(mux, adc, leds, buttons, eepromMgr, dutDetector, testRunner, hostProtocol);
// Resets the tester if loop() stops running, e.g. a hang or a hard fault.
// The longest blocking stretch is adapter arrival at boot (EEPROM read
// retries, self-test, connector sweep), well under a second; a test runs one
// pad per loop() pass (TestRunner::step).
constexpr uint32_t WATCHDOG_TIMEOUT_MS = 2000;
}  // namespace

void setup() {
    Serial.begin(115200);
#ifndef NDEBUG
    delay(1000);
#endif
    pinMode(LED_BUILTIN, OUTPUT);
    leds.begin();
    leds.bootShow();
    adc.begin();
    mux.begin();
    eeprom.begin();
    buttons.begin();
    hostProtocol.begin();
    rp2040.wdt_begin(WATCHDOG_TIMEOUT_MS);
    stateMachine.begin();
}

static void heartbeat() {
    bool ledOn = (millis() % 2000) < 20;
    static bool lastLedOn = false;
    if (ledOn != lastLedOn) {
        digitalWrite(LED_BUILTIN, ledOn);
        lastLedOn = ledOn;
    }
}

void loop() {
    rp2040.wdt_reset();
    heartbeat();
    stateMachine.update();
}