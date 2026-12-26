#pragma once

#include <cstddef>
#include <cstdint>
#include <string>

namespace ai_keyboard {

// What happened on the wireless link, for "it stopped working" reports.
// Entries hold a time, an event and two numbers. They never hold addresses,
// key assignments, text or audio. Numbers are part of the wire format: append
// new events, never renumber. desktop/link_trace.py turns them into sentences.
enum class LinkEvent : std::uint8_t {
  Boot = 1,           // value: reset reason
  Connect = 2,        // value: 1 connected, 0 failed; detail: status
  Disconnect = 3,     // detail: NimBLE reason
  Encryption = 4,     // value: 1 ok, 0 failed; detail: status
  Parameters = 5,     // value: status; detail: interval in 1.25 ms units
  VoiceSubscribe = 6, // value: 1 on, 0 off
  VoiceStart = 7,     // value: 1 with the key-press audio
  VoiceStop = 8,      // value: LinkVoiceEnd
  VoiceFlow = 9,      // value: fewest free buffers; detail: packets sent
  VoiceWaiting = 10,  // value: refusals (255 = more); detail: packets waiting
  VoiceRefused = 11,  // value: command
  Key = 12,           // value: key number; detail: 1 Bluetooth, 0 no link
  Usb = 13,           // value: 1 mounted, 0 gone
};
enum class LinkVoiceEnd : std::uint8_t { Desktop = 0, NoHeartbeat = 1, LinkLost = 2 };

struct LinkTraceEntry {
  std::uint32_t ms = 0;
  std::uint8_t event = 0;
  std::uint8_t value = 0;
  std::uint16_t detail = 0;
};
constexpr std::size_t kLinkTraceEntries = 240;
constexpr std::size_t kLinkTraceHeaderBytes = 12;
constexpr std::size_t kLinkTraceEntryBytes = 8;

// Keeps the newest entries. Not synchronized; the platform guards every call.
class LinkTrace {
 public:
  void set_storage(LinkTraceEntry* slots, std::size_t capacity);
  void add(std::uint32_t ms, LinkEvent event, std::uint32_t value,
           std::uint32_t detail);
  std::size_t size() const { return size_; }
  // Oldest first. False past the end.
  bool at(std::size_t index, LinkTraceEntry* out) const;
  std::uint32_t total() const { return total_; }

 private:
  LinkTraceEntry* slots_ = nullptr;
  std::size_t capacity_ = 0;
  std::size_t head_ = 0;
  std::size_t size_ = 0;
  std::uint32_t total_ = 0;
};

// "KLT", version, now (ms), total events ever; then the entries, little endian.
std::string encode_link_trace(const LinkTraceEntry* entries, std::size_t count,
                              std::uint32_t total, std::uint32_t now_ms);

}  // namespace ai_keyboard
