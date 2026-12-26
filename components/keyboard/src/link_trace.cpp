#include "keyboard/link_trace.h"

#include <algorithm>

namespace ai_keyboard {

void LinkTrace::set_storage(LinkTraceEntry* slots, std::size_t capacity) {
  slots_ = slots;
  capacity_ = slots == nullptr ? 0 : capacity;
  head_ = size_ = 0;
  total_ = 0;
}

void LinkTrace::add(std::uint32_t ms, LinkEvent event, std::uint32_t value,
                    std::uint32_t detail) {
  if (capacity_ == 0) return;
  auto& slot = slots_[(head_ + size_) % capacity_];
  if (size_ == capacity_) {
    head_ = (head_ + 1) % capacity_;
  } else {
    ++size_;
  }
  slot.ms = ms;
  slot.event = static_cast<std::uint8_t>(event);
  slot.value = static_cast<std::uint8_t>(std::min<std::uint32_t>(value, 0xFF));
  slot.detail = static_cast<std::uint16_t>(std::min<std::uint32_t>(detail, 0xFFFF));
  ++total_;
}

bool LinkTrace::at(std::size_t index, LinkTraceEntry* out) const {
  if (out == nullptr || index >= size_) return false;
  *out = slots_[(head_ + index) % capacity_];
  return true;
}

std::string encode_link_trace(const LinkTraceEntry* entries, std::size_t count,
                              std::uint32_t total, std::uint32_t now_ms) {
  std::string out("KLT\x01", 4);
  out.reserve(kLinkTraceHeaderBytes + count * kLinkTraceEntryBytes);
  const auto put = [&out](std::uint32_t value, int bytes) {
    for (int i = 0; i < bytes; ++i)
      out.push_back(static_cast<char>((value >> (8 * i)) & 0xFF));
  };
  put(now_ms, 4);
  put(total, 4);
  for (std::size_t i = 0; i < count; ++i) {
    put(entries[i].ms, 4);
    put(entries[i].event, 1);
    put(entries[i].value, 1);
    put(entries[i].detail, 2);
  }
  return out;
}

}  // namespace ai_keyboard
