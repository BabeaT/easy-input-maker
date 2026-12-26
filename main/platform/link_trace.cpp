#include "platform/link_trace.h"

#include <vector>

#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"

namespace easy_input {
namespace {
portMUX_TYPE trace_mux = portMUX_INITIALIZER_UNLOCKED;
ai_keyboard::LinkTrace trace;
std::uint32_t now_ms() {
  return static_cast<std::uint32_t>(esp_timer_get_time() / 1000);
}
}  // namespace

void begin_link_trace(std::uint8_t reset_reason) {
  // PSRAM: internal RAM is reserved for the radio and the microphone.
  auto* slots = static_cast<ai_keyboard::LinkTraceEntry*>(heap_caps_calloc(
      ai_keyboard::kLinkTraceEntries, sizeof(ai_keyboard::LinkTraceEntry),
      MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
  if (slots == nullptr) return;
  portENTER_CRITICAL(&trace_mux);
  trace.set_storage(slots, ai_keyboard::kLinkTraceEntries);
  portEXIT_CRITICAL(&trace_mux);
  trace_link(ai_keyboard::LinkEvent::Boot, reset_reason);
}

void trace_link(ai_keyboard::LinkEvent event, std::uint32_t value,
                std::uint32_t detail) {
  const auto now = now_ms();
  portENTER_CRITICAL(&trace_mux);
  trace.add(now, event, value, detail);
  portEXIT_CRITICAL(&trace_mux);
}

std::string export_link_trace() {
  std::vector<ai_keyboard::LinkTraceEntry> copy;
  copy.reserve(ai_keyboard::kLinkTraceEntries);
  ai_keyboard::LinkTraceEntry entry;
  // One entry per critical section, so a long copy never blocks the radio.
  for (std::size_t i = 0; i < ai_keyboard::kLinkTraceEntries; ++i) {
    portENTER_CRITICAL(&trace_mux);
    const bool more = trace.at(i, &entry);
    portEXIT_CRITICAL(&trace_mux);
    if (!more) break;
    copy.push_back(entry);
  }
  portENTER_CRITICAL(&trace_mux);
  const auto total = trace.total();
  portEXIT_CRITICAL(&trace_mux);
  return ai_keyboard::encode_link_trace(copy.data(), copy.size(), total, now_ms());
}

}  // namespace easy_input
