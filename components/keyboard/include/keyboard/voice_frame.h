#pragma once
#include <algorithm>
#include <array>
#include <cstdint>

namespace babea {
// Each 10 ms notification is independently decodable. Little endian
// session, sequence, initial PCM, IMA step index, 159 low-nibble-first deltas.
using Packet = std::array<std::uint8_t, 89>;
inline Packet encode(const std::int16_t* pcm, std::uint32_t session,
                     std::uint16_t seq, int& index) {
  static constexpr int steps[] = {
    7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,
    55,60,66,73,80,88,97,107,118,130,143,157,173,190,209,230,253,
    279,307,337,371,408,449,494,544,598,658,724,796,876,963,1060,
    1166,1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,
    3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,
    11487,12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767};
  static constexpr int adjust[] = {-1,-1,-1,-1,2,4,6,8};
  Packet p{};
  for (int j=0; j<4; ++j) p[j] = session >> (8*j);
  p[4] = seq;
  p[5] = seq >> 8;
  int pred = pcm[0];
  p[6] = pred;
  p[7] = static_cast<std::uint16_t>(pred) >> 8;
  p[8] = index;
  for (int i=0; i<159; ++i) {
    int delta = pcm[i+1] - pred;
    const bool neg = delta < 0;
    if (neg) delta = -delta;
    int step = steps[index], diff = step >> 3, code = 0;
    for (int bit=4; bit; bit >>= 1, step >>= 1) {
      if (delta >= step) {
        delta -= step;
        diff += step;
        code |= bit;
      }
    }
    pred = std::clamp(pred + (neg ? -diff : diff), -32768, 32767);
    index = std::clamp(index + adjust[code], 0, 88);
    p[9+i/2] |= (code | (neg ? 8 : 0)) << (4*(i%2));
  }
  return p;
}
}  // namespace babea
