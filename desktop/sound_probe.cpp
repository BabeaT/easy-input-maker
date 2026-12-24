// A keyboard without hardware: the firmware's own sound code behind stdin/stdout.
// Reads 64-byte HID feature reports (0x14), writes 64-byte input reports (0x15).
//
//   sound_probe FLASH_FILE REPORT_FILE [drop=N] [lose=N] [pause=N]
//
// drop: ignore every Nth request; lose: swallow every Nth reply; pause: refuse
// work for a moment every Nth request, as if a key was held. At end of input it
// stores the flash and reports which sounds the keyboard would play.
#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

#include "speaker_assets/sound_asset_reader.h"
#include "speaker_assets/speaker_assets_flash_runner.h"

using namespace easy_input::speaker_assets;

namespace {

class MemoryStorage final : public SoundBankStorage {
 public:
  std::vector<std::uint8_t> data =
      std::vector<std::uint8_t>(2U * kSoundBankSize, 0xFFU);

  SoundStorageIoResult read(SoundBankId bank, std::uint32_t offset,
                            std::uint8_t* out, std::size_t length) override {
    auto* source = range(bank, offset, length);
    if (source == nullptr) return SoundStorageIoResult::OutOfBounds;
    std::copy(source, source + length, out);
    return SoundStorageIoResult::Ok;
  }
  SoundStorageIoResult write(SoundBankId bank, std::uint32_t offset,
                             const std::uint8_t* source,
                             std::size_t length) override {
    auto* out = range(bank, offset, length);
    if (out == nullptr) return SoundStorageIoResult::OutOfBounds;
    for (std::size_t i = 0U; i < length; ++i) out[i] &= source[i];
    return SoundStorageIoResult::Ok;
  }
  SoundStorageIoResult erase(SoundBankId bank, std::uint32_t offset,
                             std::size_t length) override {
    auto* out = range(bank, offset, length);
    if (out == nullptr) return SoundStorageIoResult::OutOfBounds;
    std::fill(out, out + length, 0xFFU);
    return SoundStorageIoResult::Ok;
  }

 private:
  std::uint8_t* range(SoundBankId bank, std::uint32_t offset,
                      std::size_t length) {
    if (offset > kSoundBankSize || length > kSoundBankSize - offset) {
      return nullptr;
    }
    return data.data() + (bank == SoundBankId::A ? 0U : kSoundBankSize) +
           offset;
  }
};

class ThreadSync final : public SpeakerAssetsFlashRunnerSynchronization {
 public:
  void lock() override { exchange_.lock(); }
  void unlock() override { exchange_.unlock(); }
  void notify_worker() override {
    { std::lock_guard<std::mutex> hold(signal_mutex_); signalled_ = true; }
    signal_.notify_one();
  }
  void notify_supervisor() override {}
  void wait_worker() override {
    std::unique_lock<std::mutex> hold(signal_mutex_);
    signal_.wait(hold, [&] { return signalled_; });
    signalled_ = false;
  }

 private:
  std::mutex exchange_;
  std::mutex signal_mutex_;
  std::condition_variable signal_;
  bool signalled_ = false;
};

unsigned option(int argc, char** argv, const char* name) {
  const std::string prefix = std::string(name) + "=";
  for (int i = 3; i < argc; ++i) {
    if (std::strncmp(argv[i], prefix.c_str(), prefix.size()) == 0) {
      return static_cast<unsigned>(std::atoi(argv[i] + prefix.size()));
    }
  }
  return 0U;
}

std::uint32_t now_ms() {
  static const auto start = std::chrono::steady_clock::now();
  return static_cast<std::uint32_t>(
             std::chrono::duration_cast<std::chrono::milliseconds>(
                 std::chrono::steady_clock::now() - start).count()) + 1U;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc < 3) return 2;
#ifdef _WIN32
  _setmode(_fileno(stdin), _O_BINARY);
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  const auto drop = option(argc, argv, "drop");
  const auto lose = option(argc, argv, "lose");
  const auto pause = option(argc, argv, "pause");

  static MemoryStorage storage;
  {
    std::ifstream saved(argv[1], std::ios::binary);
    std::vector<char> bytes((std::istreambuf_iterator<char>(saved)), {});
    if (bytes.size() == storage.data.size()) {
      std::copy(bytes.begin(), bytes.end(), storage.data.begin());
    }
  }
  static ThreadSync sync;
  static SpeakerAssetsCooperativeStoreRunner runner(storage, sync);
  static SpeakerAssetsRuntimeMailbox mailbox;
  static SpeakerAssetsRuntimeCore core(0x5EEDU + now_ms(), 77U);
  std::mutex mailbox_mutex;
  std::thread([] {
    for (;;) {
      if (runner.worker_run_once() == SpeakerAssetsFlashWorkerResult::NoJob) {
        sync.wait_worker();
      }
    }
  }).detach();
  runner.publish_priority_allowed(true);

  const SpeakerAssetsRouteToken route{SpeakerAssetsTransport::Usb, 0U, 1U};
  static_cast<void>(mailbox.enqueue_route_opened(route));

  bool ended = false;
  unsigned paused_until = 0U;
  std::thread reader([&] {
    std::uint8_t report[64];
    unsigned count = 0U;
    while (std::fread(report, 1U, sizeof(report), stdin) == sizeof(report)) {
      ++count;
      if (report[0] != 0x14U || (drop != 0U && count % drop == 0U)) continue;
      std::lock_guard<std::mutex> hold(mailbox_mutex);
      if (pause != 0U && count % pause == 0U) paused_until = now_ms() + 60U;
      static_cast<void>(
          mailbox.enqueue_usb_frame(route, report + 1, 63U, now_ms()));
    }
    std::lock_guard<std::mutex> hold(mailbox_mutex);
    ended = true;
  });

  unsigned replies = 0U;
  for (;;) {
    SpeakerAssetsRuntimeMailboxRecord record{};
    bool present = false;
    bool stop = false;
    bool allowed = true;
    {
      std::lock_guard<std::mutex> hold(mailbox_mutex);
      present = mailbox.take_next(&record);
      stop = ended && !present;
      allowed = now_ms() >= paused_until;
    }
    if (allowed != runner.priority_allowed()) {
      runner.publish_priority_allowed(allowed);
    }
    if (present) static_cast<void>(core.import_mailbox_record(record));
    const auto outcome = core.step(now_ms(), allowed, &runner);
    SpeakerAssetsRuntimeStepResult result{};
    SpeakerAssetsLogicalRequestLease release{};
    static_cast<void>(outcome.inspect(&result, &release));
    if (release.admission_id != 0U) {
      std::lock_guard<std::mutex> hold(mailbox_mutex);
      static_cast<void>(mailbox.release_logical_request(release));
    }
    SpeakerAssetsRuntimeReply reply{};
    if (core.front_reply_for_route(route, &reply)) {
      std::array<std::uint8_t, kSpeakerAssetsUsbFrameBytes> wire{};
      if (encode_speaker_assets_usb_frame(reply.frame, &wire) !=
          SpeakerAssetsProtocolResult::Ok) {
        return 3;
      }
      static_cast<void>(core.remove_reply_if_sequence(reply.sequence));
      {
        std::lock_guard<std::mutex> hold(mailbox_mutex);
        static_cast<void>(mailbox.release_logical_request(reply.lease));
      }
      ++replies;
      if (lose == 0U || replies % lose != 0U) {
        std::fputc(0x15, stdout);
        std::fwrite(wire.data(), 1U, wire.size(), stdout);
        std::fflush(stdout);
      }
    } else if (result == SpeakerAssetsRuntimeStepResult::Idle ||
               result == SpeakerAssetsRuntimeStepResult::PausedForInput) {
      if (stop) break;
      std::this_thread::sleep_for(std::chrono::microseconds(100));
    }
  }
  reader.join();

  // A power cycle: only what is in flash counts.
  std::ofstream(argv[1], std::ios::binary)
      .write(reinterpret_cast<const char*>(storage.data.data()),
             static_cast<std::streamsize>(storage.data.size()));
  static ThreadSync boot_sync;
  static SpeakerAssetsCooperativeStoreRunner boot(storage, boot_sync);
  std::thread([] {
    for (;;) {
      if (boot.worker_run_once() == SpeakerAssetsFlashWorkerResult::NoJob) {
        boot_sync.wait_worker();
      }
    }
  }).detach();
  boot.publish_priority_allowed(true);
  std::ofstream report(argv[2]);
  SpeakerAssetsInternalJobHandle handle{};
  SpeakerAssetsPrepareBootReadCompletion prepared{};
  static_cast<void>(boot.start_prepare_boot_read(&handle));
  while (boot.poll_prepare_boot_read(handle, &prepared) ==
         SpeakerAssetsInternalJobPollResult::Pending) {
    std::this_thread::yield();
  }
  report << "boot " << (prepared.prepared ? prepared.asset.encoded_bytes : 0U)
         << " " << (prepared.prepared ? prepared.asset.decoded_samples : 0U)
         << " blank="
         << (prepared.acquire_result == SoundStoreResult::FactoryBlank) << "\n";
  if (prepared.prepared) {
    SoundStoreResult released{};
    static_cast<void>(boot.start_release_read(prepared.lease, &handle));
    while (boot.poll_release_read(handle, &released) ==
           SpeakerAssetsInternalJobPollResult::Pending) {
      std::this_thread::yield();
    }
  }
  std::vector<std::uint8_t> cues(512U * 1024U);
  SoundCueLoadCompletion loaded{};
  static_cast<void>(boot.start_load_cues(cues.data(), cues.size(), &handle));
  while (boot.poll_load_cues(handle, &loaded) ==
         SpeakerAssetsInternalJobPollResult::Pending) {
    std::this_thread::yield();
  }
  for (std::size_t i = 0U; i < loaded.cues.size(); ++i) {
    report << "cue " << i << " " << loaded.cues[i].bytes << " "
           << sound_crc32_iso_hdlc(cues.data() + loaded.cues[i].offset,
                                   loaded.cues[i].bytes)
           << "\n";
    if (loaded.cues[i].bytes == 0U) continue;
    // Play it with the firmware's decoder.
    SoundAssetStreamDecoder decoder;
    if (decoder.open_embedded(cues.data() + loaded.cues[i].offset,
                              loaded.cues[i].bytes) !=
        SoundAssetReadResult::Ok) {
      report << "undecodable " << i << "\n";
      continue;
    }
    std::ofstream pcm(std::string(argv[2]) + "." + std::to_string(i) + ".pcm",
                      std::ios::binary);
    std::array<std::int16_t, 480U> samples{};
    std::size_t count = 0U;
    while (decoder.decode_next(samples.data(), samples.size(), &count) ==
           SoundAssetReadResult::Ok) {
      pcm.write(reinterpret_cast<const char*>(samples.data()),
                static_cast<std::streamsize>(count * 2U));
    }
  }
  report.flush();
  std::_Exit(0);
}
