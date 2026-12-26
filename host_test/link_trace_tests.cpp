#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <vector>

#include "keyboard/link_trace.h"
#include "keyboard/status_hid_protocol.h"
#include "keyboard/voice_backlog.h"

using namespace ai_keyboard;

namespace {

void keeps_the_newest_entries() {
  std::array<LinkTraceEntry, 3> slots{};
  LinkTrace t;
  t.add(1, LinkEvent::Boot, 1, 0);  // no storage yet: ignored
  assert(t.size() == 0 && t.total() == 0);
  t.set_storage(slots.data(), slots.size());
  for (std::uint32_t i = 1; i <= 5; ++i) t.add(i, LinkEvent::Key, i, 70000);
  LinkTraceEntry e;
  assert(t.size() == 3 && t.total() == 5);
  assert(t.at(0, &e) && e.ms == 3 && e.value == 3 && e.detail == 0xFFFF);
  assert(t.at(2, &e) && e.ms == 5);
  assert(!t.at(3, &e));
}

void full_trace_fits_one_usb_reply() {
  std::vector<LinkTraceEntry> all(kLinkTraceEntries);
  all[0] = {0x01020304, 3, 7, 0x0213};
  const auto wire = encode_link_trace(all.data(), all.size(), 999, 0x0A0B0C0D);
  assert(wire.size() == kLinkTraceHeaderBytes + kLinkTraceEntries * kLinkTraceEntryBytes);
  assert(wire.size() <= kUsbConfigExportMaxLen);
  assert(wire.substr(0, 12) == std::string("KLT\x01\x0D\x0C\x0B\x0A\xE7\x03\x00\x00", 12));
  assert(wire.substr(12, 8) == std::string("\x04\x03\x02\x01\x03\x07\x13\x02", 8));

  StatusHidResponseStream stream;
  assert(stream.replace(9, wire, kLinkTraceKind));
  std::string got;
  std::array<std::uint8_t, kStatusAppCommandPayloadLen> chunk{};
  while (stream.encode_next(&chunk)) {
    assert(chunk[0] == kLinkTraceKind);
    got.append(reinterpret_cast<const char*>(chunk.data()) + 13, chunk[3] - 9);
    stream.mark_next_sent();
  }
  assert(got == wire);
}

// NimBLE keeps small and large blocks in separate pools and a small packet
// never borrows a large block. Each audio packet takes two small blocks, a
// reply takes one. Fill the pool the way transmit_voice() does.
unsigned fill_until_refused(unsigned small, bool count_all_pools, unsigned large) {
  while (small >= 2) {
    const unsigned after_payload = small - 1;
    const bool allowed = count_all_pools ? small + large > 4
                                         : voice_may_send(after_payload);
    if (!allowed) break;
    small -= 2;
  }
  return small;
}

void congested_audio_leaves_room_for_replies() {
  assert(fill_until_refused(12, true, 24) == 0);   // the old check
  assert(fill_until_refused(24, false, 12) >= kVoiceReservedBuffers);
  assert(fill_until_refused(23, false, 12) >= kVoiceReservedBuffers);
}

void counts_only_lost_heartbeats() {
  std::array<VoicePacket, 4> slots{};
  VoiceBacklog b;
  b.set_storage(slots.data(), slots.size());
  assert(b.arm(0));
  assert(b.epoch(kPrerollMaxMs) == 0 && b.lapses() == 0);
  assert(b.start(5, false, 10000));
  assert(b.stop(5) && b.lapses() == 0);
  assert(b.start(6, false, 20000));
  assert(b.epoch(20000 + kVoiceLeaseMs) == 0 && b.lapses() == 1);
}

}  // namespace

int main() {
  keeps_the_newest_entries();
  full_trace_fits_one_usb_reply();
  congested_audio_leaves_room_for_replies();
  counts_only_lost_heartbeats();
  std::puts("link trace ok");
}
