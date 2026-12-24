#include <array>
#include <cassert>
#include <cstdint>

#include "keyboard/keymap.h"
#include "keyboard/voice_backlog.h"

using ai_keyboard::VoiceBacklog;
using ai_keyboard::VoicePacket;
using State = ai_keyboard::VoiceBacklog::State;

namespace {

VoicePacket packet(std::uint8_t id) {
  VoicePacket p{};
  p[4] = id;
  return p;
}

std::uint8_t take(VoiceBacklog* backlog) {
  VoicePacket p{};
  assert(backlog->front(&p));
  backlog->pop();
  return p[4];
}

void key_press_audio_is_delivered_after_claim() {
  std::array<VoicePacket, 8> slots{};
  VoiceBacklog b;
  b.set_storage(slots.data(), slots.size());
  assert(b.arm(1000));
  const auto epoch = b.epoch(1000);
  assert(epoch != 0);
  assert(b.push(epoch, packet(1)));
  assert(b.push(epoch, packet(2)));
  VoicePacket hidden{};
  assert(!b.front(&hidden));  // nothing leaves before the desktop claims it
  assert(b.start(77, true, 1400));
  assert(b.epoch(1400) == epoch);  // capture continues without a restart
  assert(b.push(epoch, packet(3)));
  assert(take(&b) == 1);
  assert(take(&b) == 2);
  assert(take(&b) == 3);
  assert(!b.front(&hidden));
}

void plain_start_discards_preroll() {
  std::array<VoicePacket, 8> slots{};
  VoiceBacklog b;
  b.set_storage(slots.data(), slots.size());
  assert(b.arm(0));
  const auto old_epoch = b.epoch(0);
  assert(b.push(old_epoch, packet(1)));
  assert(b.start(5, false, 100));
  assert(b.size() == 0);
  assert(b.epoch(100) != old_epoch);
  assert(!b.push(old_epoch, packet(2)));
}

void unclaimed_preroll_expires() {
  std::array<VoicePacket, 4> slots{};
  VoiceBacklog b;
  b.set_storage(slots.data(), slots.size());
  assert(b.arm(UINT32_MAX - 1000U));  // deadline crosses clock wrap
  const auto epoch = b.epoch(UINT32_MAX - 1000U);
  assert(b.push(epoch, packet(1)));
  assert(b.epoch(1998U) == epoch);
  assert(b.epoch(1999U) == 0);
  assert(b.state() == State::Idle);
  assert(b.size() == 0);
  assert(b.start(9, true, 2000));
  assert(b.size() == 0);
}

void second_press_restarts_unclaimed_preroll() {
  std::array<VoicePacket, 4> slots{};
  VoiceBacklog b;
  b.set_storage(slots.data(), slots.size());
  assert(b.arm(0));
  const auto first = b.epoch(0);
  assert(b.push(first, packet(1)));
  assert(b.arm(500));
  assert(b.epoch(500) != first);
  assert(b.size() == 0);
}

void lease_and_token_are_enforced() {
  std::array<VoicePacket, 4> slots{};
  VoiceBacklog b;
  b.set_storage(slots.data(), slots.size());
  assert(!b.start(0, false, 0));
  assert(b.start(7, false, 0));
  assert(!b.start(8, false, 10));
  assert(!b.arm(10));  // the key that ends a dictation must not restart it
  assert(!b.renew(8, 100));
  assert(b.renew(7, 2000));
  assert(b.epoch(1990) != 0);  // slightly older clock sample
  assert(b.epoch(4499) != 0);
  assert(b.epoch(4500) == 0);
  assert(!b.renew(7, 4501));
  assert(b.start(9, false, 5000));
  assert(!b.stop(7));
  assert(b.stop(9));
  assert(b.epoch(5001) == 0);
}

void overflow_keeps_newest_audio() {
  std::array<VoicePacket, 3> slots{};
  VoiceBacklog b;
  b.set_storage(slots.data(), slots.size());
  assert(b.start(7, false, 0));
  const auto epoch = b.epoch(0);
  for (std::uint8_t i = 1; i <= 5; ++i) {
    assert(b.push(epoch, packet(i)));
  }
  assert(b.dropped() == 2);
  assert(take(&b) == 3);
  assert(take(&b) == 4);
  assert(take(&b) == 5);
}

void missing_storage_refuses_sessions() {
  VoiceBacklog b;
  assert(!b.arm(0));
  assert(!b.start(1, false, 0));
  assert(b.epoch(0) == 0);
}

void only_voice_keys_arm_the_microphone() {
  using ai_keyboard::Action;
  using ai_keyboard::ActionKind;
  using ai_keyboard::is_voice_trigger;
  assert(is_voice_trigger({ActionKind::VoicePttHold, ""}));
  assert(is_voice_trigger({ActionKind::EditPttHold, ""}));
  assert(is_voice_trigger({ActionKind::Hotkey, "F13"}));
  assert(is_voice_trigger({ActionKind::Hotkey, "F14"}));
  assert(is_voice_trigger({ActionKind::Hotkey, "F15"}));
  assert(!is_voice_trigger({ActionKind::Hotkey, "F16"}));
  assert(!is_voice_trigger({ActionKind::Hotkey, "Ctrl+F13"}));
  assert(!is_voice_trigger({ActionKind::Copy, ""}));
  assert(!is_voice_trigger({ActionKind::Disabled, ""}));
}

}  // namespace

int main() {
  key_press_audio_is_delivered_after_claim();
  plain_start_discards_preroll();
  unclaimed_preroll_expires();
  second_press_restarts_unclaimed_preroll();
  lease_and_token_are_enforced();
  overflow_keeps_newest_audio();
  missing_storage_refuses_sessions();
  only_voice_keys_arm_the_microphone();
  return 0;
}
