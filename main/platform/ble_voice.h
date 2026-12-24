#pragma once
#include <cstdint>
namespace easy_input {
// Capture epoch of the wireless microphone, or 0 when it must be off.
std::uint32_t voice_epoch();
void queue_voice(std::uint32_t epoch, const std::int16_t* samples);
// Buffer audio from the key press until the desktop claims it. Returns false
// unless a desktop is already subscribed to the voice stream.
bool arm_voice_preroll();
}
