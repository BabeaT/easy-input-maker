#include <cassert>
#include <cstdint>
#include <limits>

#include "keyboard/key_cue.h"

using ai_keyboard::InputId;
using ai_keyboard::KeyCueCoordinator;
using ai_keyboard::KeyCueOutput;
using ai_keyboard::KeyCueStep;
using ai_keyboard::kKeyCueCount;
using ai_keyboard::kKeyCueNone;

namespace {

constexpr KeyCueOutput kClosed{true, false, false, true};
constexpr KeyCueOutput kOpen{true, false, true, false};
constexpr KeyCueOutput kBusy{true, true, true, false};
constexpr KeyCueOutput kSettling{true, false, false, false};

void every_input_has_one_slot() {
  assert(ai_keyboard::key_cue_for_input(InputId::Key1) == 0U);
  assert(ai_keyboard::key_cue_for_input(InputId::Key8) == 7U);
  assert(ai_keyboard::key_cue_for_input(InputId::EncoderLeft) == 8U);
  assert(ai_keyboard::key_cue_for_input(InputId::EncoderRight) == 9U);
  assert(ai_keyboard::key_cue_for_input(InputId::EncoderPress) == 10U);
  assert(ai_keyboard::key_cue_for_input(InputId::Count) == kKeyCueNone);
}

void press_opens_plays_and_releases_after_idle() {
  KeyCueCoordinator cues;
  assert(cues.next(kClosed, 100U) == KeyCueStep::None);
  cues.request(3U, false, 100U);
  assert(cues.next(kClosed, 100U) == KeyCueStep::OpenOutput);
  assert(cues.next(kOpen, 100U) == KeyCueStep::Play);
  assert(cues.pending() == 3U);
  cues.consume(100U);
  assert(cues.next(kBusy, 400U) == KeyCueStep::None);
  assert(cues.next(kOpen, 500U) == KeyCueStep::None);
  std::uint32_t deadline = 0U;
  assert(cues.next_deadline_ms(kOpen, 500U, &deadline));
  assert(deadline == 400U + KeyCueCoordinator::kIdleCloseMs);
  assert(cues.next(kOpen, deadline) == KeyCueStep::CloseOutput);
  assert(cues.next_deadline_ms(kSettling, deadline, &deadline));
  assert(!cues.next_deadline_ms(kClosed, deadline, &deadline));
  assert(cues.next(kClosed, deadline) == KeyCueStep::None);
}

void a_new_key_replaces_but_a_detent_does_not() {
  KeyCueCoordinator cues;
  cues.request(8U, true, 10U);
  assert(cues.next(kBusy, 10U) == KeyCueStep::None);
  assert(cues.pending() == kKeyCueNone);
  cues.request(1U, false, 20U);
  assert(cues.next(kBusy, 20U) == KeyCueStep::StopCurrent);
  // A detent cannot displace a key that is still waiting.
  cues.request(9U, true, 21U);
  assert(cues.pending() == 1U);
  assert(cues.next(kOpen, 30U) == KeyCueStep::Play);
}

void the_microphone_wins_and_nothing_plays_late() {
  KeyCueCoordinator cues;
  auto blocked = kBusy;
  blocked.allowed = false;
  cues.request(1U, false, 10U);
  assert(cues.next(blocked, 10U) == KeyCueStep::StopCurrent);
  assert(cues.pending() == kKeyCueNone);
  blocked.busy = false;
  assert(cues.next(blocked, 11U) == KeyCueStep::CloseOutput);
  assert(cues.next(kClosed, 12U) == KeyCueStep::None);

  cues.request(1U, false, 100U);
  assert(cues.next(kSettling, 100U) == KeyCueStep::None);
  assert(cues.next(kClosed, 100U + KeyCueCoordinator::kStaleAfterMs + 1U) ==
         KeyCueStep::None);
}

void a_failed_open_is_not_retried() {
  KeyCueCoordinator cues;
  cues.request(1U, false, 10U);
  assert(cues.next(kClosed, 10U) == KeyCueStep::OpenOutput);
  cues.consume(10U);
  assert(cues.next(kClosed, 10U) == KeyCueStep::None);
}

void invalid_requests_and_clock_wrap_are_safe() {
  KeyCueCoordinator cues;
  cues.request(kKeyCueCount, false, 0U);
  assert(cues.pending() == kKeyCueNone);
  const auto late = std::numeric_limits<std::uint32_t>::max() - 5U;
  cues.request(2U, false, late);
  assert(cues.next(kOpen, 20U) == KeyCueStep::Play);
}

}  // namespace

int main() {
  every_input_has_one_slot();
  press_opens_plays_and_releases_after_idle();
  a_new_key_replaces_but_a_detent_does_not();
  the_microphone_wins_and_nothing_plays_late();
  a_failed_open_is_not_retried();
  invalid_requests_and_clock_wrap_are_safe();
  return 0;
}
