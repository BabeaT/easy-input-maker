#pragma once

#include <cstddef>
#include <cstdint>

#include "keyboard/keymap.h"

namespace ai_keyboard {

// Slot order shared with the sound bank triggers: KEY1-KEY8, then encoder
// left, right and press.
inline constexpr std::size_t kKeyCueCount = 11U;
inline constexpr std::size_t kKeyCueNone = kKeyCueCount;

std::size_t key_cue_for_input(InputId input);

enum class KeyCueStep : std::uint8_t {
  None,
  // Cancel the sound that is playing now.
  StopCurrent,
  OpenOutput,
  Play,
  // Give the I2S channel and worker stack back to the heap.
  CloseOutput,
};

struct KeyCueOutput {
  // False while the microphone is in use or Boot still owns the speaker.
  bool allowed = false;
  bool busy = false;
  bool ready = false;
  bool closed = true;
};

// Decides when a stored key sound may reach the speaker. It owns no hardware:
// the platform owner executes one returned step per pass.
//
// - the microphone always wins, and a sound it displaced is not played later;
// - a new key replaces the sound that is playing;
// - a knob detent never interrupts, so fast turning cannot stutter;
// - the output is released after a short idle time.
class KeyCueCoordinator {
 public:
  static constexpr std::uint32_t kStaleAfterMs = 200U;
  static constexpr std::uint32_t kIdleCloseMs = 5000U;
  static constexpr std::uint32_t kSettleRetryMs = 10U;

  void request(std::size_t cue, bool encoder_turn, std::uint32_t now_ms);
  KeyCueStep next(const KeyCueOutput& output, std::uint32_t now_ms);

  std::size_t pending() const { return pending_; }
  // The owner calls this after Play or a failed OpenOutput. One request is
  // attempted at most once, so a broken output cannot retry forever.
  void consume(std::uint32_t now_ms);

  bool next_deadline_ms(const KeyCueOutput& output,
                        std::uint32_t now_ms,
                        std::uint32_t* deadline_ms) const;

 private:
  std::size_t pending_ = kKeyCueNone;
  bool pending_turn_ = false;
  std::uint32_t requested_ms_ = 0U;
  std::uint32_t last_used_ms_ = 0U;
};

}  // namespace ai_keyboard
