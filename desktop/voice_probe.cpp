#include "keyboard/voice_frame.h"
#include <cstdio>
#include <fcntl.h>
#include <io.h>

int main() {
  _setmode(_fileno(stdin), _O_BINARY);
  _setmode(_fileno(stdout), _O_BINARY);
  std::int16_t data[160];
  int index = 0;
  std::uint16_t seq = 65534;
  while (std::fread(data, sizeof(data), 1, stdin)) {
    auto packet = babea::encode(data, 123, seq++, index);
    if (!std::fwrite(packet.data(), packet.size(), 1, stdout)) return 1;
  }
  return 0;
}
