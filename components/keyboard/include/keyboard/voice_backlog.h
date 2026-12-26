#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace ai_keyboard {

// Lifetime and buffering of one wireless microphone session.
//
//   Idle --arm()--> Prerecording --start(keep)--> Streaming --stop/lease--> Idle
//   Idle ------------start()--------------------> Streaming
//
// A physical voice key arms the microphone before the desktop has reacted, so
// the first words are kept on the keyboard. The desktop then either claims
// that audio (start with keep_preroll) or starts from "now". Audio that nobody
// claims is discarded after kPrerollMaxMs and never leaves the device.
//
// The class is not synchronized. The platform adapter guards every call with
// one critical section because the microphone task produces, the Bluetooth
// host task consumes and the input task arms.
constexpr std::size_t kVoicePacketBytes = 89;  // one 10 ms packet
using VoicePacket = std::array<std::uint8_t, kVoicePacketBytes>;
// Audio must never take the last small Bluetooth buffers. The reply to the
// desktop's heartbeat needs one and a key report needs two; a reply that finds
// none is lost for good, and the PC then drops the link after 30 s.
constexpr unsigned kVoiceReservedBuffers = 6;
// ``free_buffers`` is counted after the packet's own buffer was taken. Sending
// takes one more for the notification header.
constexpr bool voice_may_send(unsigned free_buffers) {
  return free_buffers >= kVoiceReservedBuffers + 1;
}
constexpr std::uint32_t kPrerollMaxMs = 3000;
constexpr std::uint32_t kVoiceLeaseMs = 2500;

class VoiceBacklog {
 public:
  enum class State : std::uint8_t { Idle, Prerecording, Streaming };

  // Storage is supplied by the caller (PSRAM on the device). Without storage
  // every session request is refused.
  void set_storage(VoicePacket* slots, std::size_t capacity);

  bool arm(std::uint32_t now_ms);
  bool start(std::uint32_t token, bool keep_preroll, std::uint32_t now_ms);
  bool renew(std::uint32_t token, std::uint32_t now_ms);
  bool stop(std::uint32_t token);
  void cancel();

  // Current capture epoch, or 0. Applies the pre-roll and lease deadlines.
  std::uint32_t epoch(std::uint32_t now_ms);
  State state() const { return state_; }
  std::uint32_t token() const { return token_; }

  // Producer. A full buffer drops its oldest packet; the packet sequence
  // number then shows the desktop exactly how much was lost.
  bool push(std::uint32_t epoch, const VoicePacket& packet);

  // Consumer. Packets are only visible while Streaming, and stay queued until
  // pop() so a refused notification can be retried.
  bool front(VoicePacket* packet) const;
  void pop();
  std::size_t size() const { return size_; }
  std::uint32_t dropped() const { return dropped_; }
  // Sessions that ended because the desktop's heartbeat stopped arriving.
  std::uint32_t lapses() const { return lapses_; }

 private:
  void clear_packets();
  void begin_epoch();

  VoicePacket* slots_ = nullptr;
  std::size_t capacity_ = 0;
  std::size_t head_ = 0;
  std::size_t size_ = 0;
  State state_ = State::Idle;
  std::uint32_t epoch_ = 0;
  std::uint32_t token_ = 0;
  std::uint32_t deadline_base_ms_ = 0;
  std::uint32_t dropped_ = 0;
  std::uint32_t lapses_ = 0;
};

}  // namespace ai_keyboard
