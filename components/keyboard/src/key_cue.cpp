#include "keyboard/key_cue.h"

namespace ai_keyboard {

std::size_t key_cue_for_input(InputId input) {
  switch (input) {
    case InputId::Key1:
      return 0U;
    case InputId::Key2:
      return 1U;
    case InputId::Key3:
      return 2U;
    case InputId::Key4:
      return 3U;
    case InputId::Key5:
      return 4U;
    case InputId::Key6:
      return 5U;
    case InputId::Key7:
      return 6U;
    case InputId::Key8:
      return 7U;
    case InputId::EncoderLeft:
      return 8U;
    case InputId::EncoderRight:
      return 9U;
    case InputId::EncoderPress:
      return 10U;
    case InputId::Count:
      break;
  }
  return kKeyCueNone;
}

void KeyCueCoordinator::request(std::size_t cue,
                                bool encoder_turn,
                                std::uint32_t now_ms) {
  if (cue >= kKeyCueCount ||
      (encoder_turn && pending_ != kKeyCueNone && !pending_turn_)) {
    return;
  }
  pending_ = cue;
  pending_turn_ = encoder_turn;
  requested_ms_ = now_ms;
}

void KeyCueCoordinator::consume(std::uint32_t now_ms) {
  pending_ = kKeyCueNone;
  pending_turn_ = false;
  last_used_ms_ = now_ms;
}

KeyCueStep KeyCueCoordinator::next(const KeyCueOutput& output,
                                   std::uint32_t now_ms) {
  if (pending_ != kKeyCueNone &&
      (!output.allowed || (output.busy && pending_turn_) ||
       now_ms - requested_ms_ > kStaleAfterMs)) {
    pending_ = kKeyCueNone;
    pending_turn_ = false;
  }

  if (output.busy) {
    last_used_ms_ = now_ms;
    return !output.allowed || pending_ != kKeyCueNone
               ? KeyCueStep::StopCurrent
               : KeyCueStep::None;
  }
  if (pending_ != kKeyCueNone) {
    if (output.ready) {
      return KeyCueStep::Play;
    }
    // Not closed and not ready means teardown is still settling.
    return output.closed ? KeyCueStep::OpenOutput : KeyCueStep::None;
  }
  if (!output.closed &&
      (!output.allowed || !output.ready ||
       now_ms - last_used_ms_ >= kIdleCloseMs)) {
    return KeyCueStep::CloseOutput;
  }
  return KeyCueStep::None;
}

bool KeyCueCoordinator::next_deadline_ms(const KeyCueOutput& output,
                                         std::uint32_t now_ms,
                                         std::uint32_t* deadline_ms) const {
  // Playback itself ends with a worker notification.
  if (deadline_ms == nullptr || output.busy || output.closed) {
    return false;
  }
  if (!output.ready || !output.allowed || pending_ != kKeyCueNone ||
      now_ms - last_used_ms_ >= kIdleCloseMs) {
    *deadline_ms = now_ms + kSettleRetryMs;
  } else {
    *deadline_ms = last_used_ms_ + kIdleCloseMs;
  }
  return true;
}

}  // namespace ai_keyboard
