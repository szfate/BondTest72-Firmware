#pragma once
#include <stdint.h>
#include "test/result.h"
#include "test/pad_map.h"
#include "adapter/eeprom_layout.h"

// Serial protocol version, reported as proto= on HELLO. Bump it whenever a
// command or message format changes, so host tools can detect firmware that is
// too old (or too new) for them. HELLO without proto= means version 1.
//   1 — original protocol
//   2 — LIST_PADMAPS, SET_DEFAULT_PADMAP, OK reply to SET_PADMAP,
//       active= on ADAPTER/ADAPTER_DETECTED/TEST_START, state= on ADAPTER,
//       type= on PAD
//   3 — PROVISION fields validated (ERROR INVALID_FIELD); over-long lines
//       answered with ERROR LINE_TOO_LONG instead of running truncated;
//       GET_RESULTS with no result answered with ERROR NO_RESULTS
//   4 — commands are read during a test: queries answered, the rest refused
//       with ERROR BUSY; a test ends without SUMMARY when the adapter is
//       removed (EVENT ADAPTER_REMOVED)
//   5 — SET_BUTTON enables/disables the START button; EVENT BUTTON_IGNORED
//       on a press while it is disabled; button= on HELLO and ADAPTER
constexpr uint8_t PROTOCOL_VERSION = 5;

enum class ErrorCode : uint8_t {
    NO_ADAPTER            = 1,
    BUSY                  = 2,
    UNKNOWN_PADMAP        = 3,
    PROVISION_FAILED      = 4,  // PROVISION rejected — malformed request or refused write at provision time
    NOT_IMPLEMENTED       = 5,
    MISSING_FIELD         = 6,  // required field omitted (PROVISION, SET_BUTTON)
    ADAPTER_NOT_PROVISIONED = 7,  // EEPROM chip present but blank — needs PROVISION before use
    WRONG_STATE             = 8,  // command not valid in the tester's current state
    EEPROM_WRITE_FAILED     = 9,  // reserved, never emitted — write failures are reported as EVENT FAULT
    PADMAP_INCOMPATIBLE     = 10, // pad map exists but is written for a different adapter pinout
    INVALID_FIELD           = 11, // PROVISION/SET_BUTTON field malformed or out of range (msg=INVALID_<FIELD>)
    LINE_TOO_LONG           = 12, // line exceeded the receive buffer and was discarded
    NO_RESULTS              = 13, // GET_RESULTS with no test run since the adapter was detected
};

enum class HostCommand : uint8_t {
    NONE,
    RUN,
    GET_RESULTS,
    SET_PADMAP,
    PROVISION,
    PROVISION_INVALID,
    GET_ADAPTER,
    HELLO,
    LIST_PADMAPS,
    SET_DEFAULT_PADMAP,
    SET_BUTTON,
};

class HostProtocol {
public:
    void        begin();
    HostCommand poll();
    // id= argument of the last SET_PADMAP / SET_DEFAULT_PADMAP. PADMAP_UNSET
    // when the line had no usable id, which no registered pad map matches.
    uint8_t     padmapIdArg() const { return _padmapIdArg; }

    const ProvisionRequest& provisionRequest() const { return _provision; }
    // INVALID_<FIELD> naming the first bad field of the last PROVISION_INVALID.
    const char* provisionError() const { return _provisionError; }

    // enabled= of the last SET_BUTTON: 0 or 1, or BUTTON_ARG_MISSING /
    // BUTTON_ARG_INVALID, which the state machine answers with an error.
    static constexpr uint8_t BUTTON_ARG_MISSING = 0xFF;
    static constexpr uint8_t BUTTON_ARG_INVALID = 0xFE;
    uint8_t     buttonEnabledArg() const { return _buttonEnabledArg; }

    // A host has the port open (USB CDC DTR asserted). Hosts that never
    // assert DTR read as not connected.
    bool        hostConnected() const;

    void setAdapterUid(const char* uid16);

    // activePadMap may be nullptr (no compatible map); active= is then omitted.
    void sendAdapterInfo(uint8_t hwId, const uint8_t (&padmapIds)[AdapterBase::PADMAP_ID_COUNT],
                         const PadMap* activePadMap,
                         uint32_t lifespan, uint32_t dateOfManufacture,
                         uint32_t insertions, uint32_t tests, bool eol,
                         bool dutPresent, const char* state, bool buttonEnabled);
    void sendAdapterDetected(uint8_t hwId, const uint8_t (&padmapIds)[AdapterBase::PADMAP_ID_COUNT],
                             const PadMap* activePadMap);
    // One LIST_PADMAPS entry. The caller sends the terminating OK line.
    void sendPadmapEntry(const PadMap& padMap, bool isDefault, bool isActive);
    void sendAdapterRemoved();
    void sendDutInserted();
    void sendDutRemoved();
    void sendTestStart(uint8_t hwId, const uint8_t (&padmapIds)[AdapterBase::PADMAP_ID_COUNT], const PadMap* padMap,
                       uint32_t insertions, uint32_t tests);
    void sendEolWarning(uint32_t insertionCount);
    void sendWrongOrientation();
    void sendButtonIgnored();
    void sendPadResult(uint8_t slot, uint8_t adapterPin, uint8_t diePad, TestStrategy strategy,
                       PadType padType, MeasureDirections dirs, const PadResult& r);
    void sendSlotStatus(uint8_t slot, bool present, bool tested);
    void sendSummary(const TestResult& result);
    void sendError(ErrorCode code, const char* msg);
    void sendFault(const char* msg);
    void sendOk(const char* what);
    void sendOkPadmap(const char* what, uint8_t padmapId);  // "OK <what> id=<padmapId>"
    void sendHello(bool buttonEnabled);

private:
    enum class KvStatus : uint8_t { ABSENT, OK, INVALID };

    HostCommand processLine(const char* line);
    HostCommand parseProvision(const char* args);
    static KvStatus parseKvUint(const char* kv, const char* key, uint32_t& out);
    static KvStatus parseKvUintList(const char* kv, const char* key, uint8_t* out, uint8_t maxCount);
    void printPadmapList(const uint8_t (&padmapIds)[AdapterBase::PADMAP_ID_COUNT]);
    void printActivePadmap(const PadMap* activePadMap);
    void printBondThreshold(const PadMap* padMap);
    void printCapSchedule(const PadMap* padMap);

    char     _lineBuf[256];
    uint16_t _lineLen           = 0;
    bool     _lineOverflow      = false;  // chars were dropped; the line is answered LINE_TOO_LONG
    uint8_t  _padmapIdArg       = EepromData::PADMAP_UNSET;
    ProvisionRequest _provision;  // markUnset()ed at the start of each PROVISION parse
    const char* _provisionError = nullptr;
    uint8_t  _buttonEnabledArg  = BUTTON_ARG_MISSING;
    char     _adapterUid[17]    = {};  // aid= on the wire — adapter's AT21CS01 serial (HELLO's uid= is the tester's own board ID)
};
