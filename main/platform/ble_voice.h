#pragma once
#include <cstdint>
namespace easy_input {
std::uint32_t voice_epoch();
void queue_voice(std::uint32_t epoch, const std::int16_t* samples);
}
