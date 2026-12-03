#pragma once
#include "state.h"
#include "adapter/eeprom_layout.h"   // EepromData by value
#include "adapter/eeprom_manager.h"  // EepromManager::ReadResult
#include "test/result.h"
#include "host_protocol.h"
#include "led_manager.h"

// By-value members and nested enums above need full definitions; everything
// else in this header is a reference/pointer/enum — forward-declared so
// editing a hal/test header doesn't recompile every consumer of this one.
class   MuxController;
class   AdcDriver;
class   SK6812Controller;
class   Buttons;
class   AdapterBase;
struct  PadMap;
class   DutDetector;
class   TestRunner;
class   HostProtocol;
enum class DutEvent : uint8_t;

constexpr uint32_t ADAPTER_POLL_INTERVAL_MS       = 1500;  // adapter liveness while one is present
constexpr uint32_t ADAPTER_POLL_INTERVAL_FAST_MS  = 100;   // insertion poll in NO_ADAPTER; liveness while TESTING
constexpr uint8_t  BOOT_INIT_ATTEMPTS        = 3;    // adapter EEPROM reads at power-up before a read failure latches FAULT
constexpr uint32_t ADAPTER_INSERT_SETTLE_MS  = 100;  // wait after adapter presence first detected before the first EEPROM read — half-seated contacts read as garbage/blank
constexpr uint32_t DUT_INSERT_SETTLE_MS      = 1000;  // debounce: ignore poll after insertion until connector is seated
constexpr uint32_t DUT_POLL_INTERVAL_MS      = 250;   // DUT presence cadence — owned by the app's poll loop, not the detector
constexpr uint32_t HOST_LINK_POLL_INTERVAL_MS = 100;  // host-port-closed check while the host has the START button disabled

class StateMachine {
public:
    StateMachine(MuxController&    mux,
                 AdcDriver&        adc,
                 SK6812Controller& leds,
                 Buttons&          buttons,
                 EepromManager&    eepromMgr,
                 DutDetector&      dutDetector,
                 TestRunner&       testRunner,
                 HostProtocol&     hostProtocol);

    void begin();   // call once from setup()
    void update();  // call every loop()

private:
    void transition(State next);
    void handleAdapterArrival(bool initOk);
    // Both return false after escalating to EVENT FAULT + FAULT state.
    bool checkAdapter();     // self-test, then sweepConnector(); after every successful tryInitAdapter()
    bool sweepConnector();   // connector isolation sweep; a short only counts with the socket empty
    void handleDutEvent(DutEvent ev);
    void handleCommand(HostCommand cmd);
    void pollAdapterLiveness(uint32_t now);
    void pollDut(uint32_t now);
    void pollAdapterInsertion(uint32_t now);
    void pollHostLink(uint32_t now);  // re-enables the START button when the host that disabled it goes away
    void handleSetButton();
    bool tryInitAdapter();
    bool eepromReadFailed() const;  // last tryInitAdapter() couldn't read the EEPROM — retryable
    bool provisionEeprom(const ProvisionRequest& req);
    void sendNoAdapterError();

    // Pad map selection. The adapter EEPROM's padmap list supplies the default
    // (first compatible entry); the host may switch to any built-in pad map
    // whose pinout matches the adapter for the rest of the adapter session.
    void selectPadMap();                                // default for a newly detected adapter
    bool padMapFitsAdapter(const PadMap* map) const;    // registered map, matching pinout
    const PadMap* findCompatiblePadMap(uint8_t id);     // nullptr + host ERROR if not usable
    void activatePadMap(const PadMap* map);             // switch + re-sense the DUT under it
    void syncStateToDut();                              // READY/WRONG_ORIENTATION/ADAPTER_DETECTED from a primed detector
    void handleSetPadMap();
    void handleSetDefaultPadMap();
    void handleListPadMaps();
    bool checkAdapterAlive();  // returns false and transitions to NO_ADAPTER if adapter gone
    void startTest();
    void finishTest();
    void tryStartTest();
    void sendResults();
    // Returns false (after escalating to EVENT FAULT + FAULT state) if the
    // write did not verify even after EepromManager's retry.
    bool flushEeprom();

    MuxController&    _mux;
    AdcDriver&        _adc;
    LedManager        _ledManager;
    Buttons&          _buttons;
    EepromManager&     _eepromMgr;
    DutDetector&      _dutDetector;
    TestRunner&       _testRunner;
    HostProtocol&     _hostProtocol;

    State         _state           = State::NO_ADAPTER;
    AdapterBase*  _adapter         = nullptr;
    const PadMap* _padMap          = nullptr;
    const PadMap* _lastResultPadMap = nullptr;  // pad map active when _lastResult was captured; a later SET_PADMAP must not relabel it
    TestResult    _lastResult      = {};
    EepromData    _eepromData;
    EepromManager::ReadResult _lastEepromResult = EepromManager::ReadResult::Blank;

    uint32_t      _lastAdapterLivePoll   = 0;  // liveness cadence while an adapter is present (faster while testing)
    uint32_t      _lastAdapterInsertPoll = 0;  // 100 ms insertion cadence while in NO_ADAPTER — separate so the cadences can't fight
    uint32_t      _adapterSettleUntil = 0;  // 0 = not detecting; else don't init adapter until this time (insertion settle)
    uint32_t      _lastDutPoll      = 0;
    uint32_t      _dutSettleUntil   = 0;

    bool          _buttonEnabled         = true;   // SET_BUTTON; not stored, so a reset re-enables it
    bool          _buttonReenableOnClose = false;  // host had the port open when it disabled the button
    uint32_t      _lastHostLinkPoll      = 0;
};
