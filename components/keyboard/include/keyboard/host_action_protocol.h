#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <string_view>

#include "keyboard/fixed_text_protocol.h"
#include "keyboard/status_hid_protocol.h"

namespace ai_keyboard {

inline constexpr std::string_view kHostActionPrefix = "host_action:";
inline constexpr std::size_t kHostActionUuidLen = 36;
inline constexpr std::uint8_t kHostActionReportId = kFixedTextAppCommandReportId;
inline constexpr std::uint8_t kHostActionCommandKind = 0x05;
inline constexpr std::size_t kHostActionPayloadLen =
    kFixedTextAppCommandPayloadLen;

static_assert(kHostActionCommandKind != kStatusResponseCommandKind);
static_assert(kFixedTextAppCommandHeaderLen + kHostActionUuidLen <=
              kHostActionPayloadLen);

inline bool is_canonical_host_action(std::string_view value) {
  if (value.size() != kHostActionPrefix.size() + kHostActionUuidLen ||
      value.substr(0, kHostActionPrefix.size()) != kHostActionPrefix) {
    return false;
  }
  const auto uuid = value.substr(kHostActionPrefix.size());
  for (std::size_t index = 0; index < uuid.size(); ++index) {
    const char ch = uuid[index];
    if (index == 8 || index == 13 || index == 18 || index == 23) {
      if (ch != '-') {
        return false;
      }
    } else if (!((ch >= '0' && ch <= '9') ||
                 (ch >= 'a' && ch <= 'f'))) {
      return false;
    }
  }
  return true;
}

// The HID caller supplies Report ID 0x11 separately. Invalid input leaves
// no stale report bytes in the output buffer.
inline bool encode_host_action_v1(
    std::string_view value,
    std::array<std::uint8_t, kHostActionPayloadLen>* out) {
  if (out == nullptr) {
    return false;
  }
  out->fill(0);
  if (!is_canonical_host_action(value)) {
    return false;
  }
  (*out)[0] = kHostActionCommandKind;
  (*out)[1] = 0;
  (*out)[2] = 1;
  (*out)[3] = static_cast<std::uint8_t>(kHostActionUuidLen);
  const auto uuid = value.substr(kHostActionPrefix.size());
  for (std::size_t index = 0; index < uuid.size(); ++index) {
    (*out)[kFixedTextAppCommandHeaderLen + index] =
        static_cast<std::uint8_t>(uuid[index]);
  }
  return true;
}

}  // namespace ai_keyboard
