#include "keyboard/voice_backlog.h"

namespace ai_keyboard {

void VoiceBacklog::set_storage(VoicePacket* slots, std::size_t capacity) {
  slots_ = slots;
  capacity_ = slots == nullptr ? 0 : capacity;
  cancel();
}

void VoiceBacklog::clear_packets() {
  head_ = 0;
  size_ = 0;
}

void VoiceBacklog::begin_epoch() {
  clear_packets();
  dropped_ = 0;
  if (++epoch_ == 0) {
    ++epoch_;
  }
}

bool VoiceBacklog::arm(std::uint32_t now_ms) {
  if (capacity_ == 0) {
    return false;
  }
  (void)epoch(now_ms);
  if (state_ == State::Streaming) {
    return false;
  }
  // A second press while still unclaimed restarts the recording at that press.
  begin_epoch();
  state_ = State::Prerecording;
  token_ = 0;
  deadline_base_ms_ = now_ms;
  return true;
}

bool VoiceBacklog::start(std::uint32_t token,
                         bool keep_preroll,
                         std::uint32_t now_ms) {
  if (capacity_ == 0 || token == 0) {
    return false;
  }
  (void)epoch(now_ms);
  if (state_ == State::Streaming) {
    return false;
  }
  if (state_ != State::Prerecording || !keep_preroll) {
    begin_epoch();
  }
  state_ = State::Streaming;
  token_ = token;
  deadline_base_ms_ = now_ms;
  return true;
}

bool VoiceBacklog::renew(std::uint32_t token, std::uint32_t now_ms) {
  if (epoch(now_ms) == 0 || state_ != State::Streaming || token != token_) {
    return false;
  }
  deadline_base_ms_ = now_ms;
  return true;
}

bool VoiceBacklog::stop(std::uint32_t token) {
  if (state_ != State::Streaming || token != token_) {
    return false;
  }
  cancel();
  return true;
}

void VoiceBacklog::cancel() {
  state_ = State::Idle;
  token_ = 0;
  clear_packets();
}

std::uint32_t VoiceBacklog::epoch(std::uint32_t now_ms) {
  if (state_ == State::Idle) {
    return 0;
  }
  const auto limit =
      state_ == State::Streaming ? kVoiceLeaseMs : kPrerollMaxMs;
  // Signed, because a caller may have sampled its clock just before another
  // task renewed the lease.
  if (static_cast<std::int32_t>(now_ms - deadline_base_ms_) >=
      static_cast<std::int32_t>(limit)) {
    if (state_ == State::Streaming) ++lapses_;
    cancel();
    return 0;
  }
  return epoch_;
}

bool VoiceBacklog::push(std::uint32_t epoch, const VoicePacket& packet) {
  if (state_ == State::Idle || epoch != epoch_ || capacity_ == 0) {
    return false;
  }
  if (size_ == capacity_) {
    head_ = (head_ + 1) % capacity_;
    --size_;
    ++dropped_;
  }
  slots_[(head_ + size_) % capacity_] = packet;
  ++size_;
  return true;
}

bool VoiceBacklog::front(VoicePacket* packet) const {
  if (packet == nullptr || state_ != State::Streaming || size_ == 0) {
    return false;
  }
  *packet = slots_[head_];
  return true;
}

void VoiceBacklog::pop() {
  if (size_ == 0) {
    return;
  }
  head_ = (head_ + 1) % capacity_;
  --size_;
}

}  // namespace ai_keyboard
