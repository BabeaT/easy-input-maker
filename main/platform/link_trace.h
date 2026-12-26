#pragma once
#include <cstdint>
#include <string>
#include "keyboard/link_trace.h"
namespace easy_input {
// Safe from any task, not from interrupts. Does nothing before begin.
void begin_link_trace(std::uint8_t reset_reason);
void trace_link(ai_keyboard::LinkEvent event, std::uint32_t value = 0,
                std::uint32_t detail = 0);
std::string export_link_trace();
}
