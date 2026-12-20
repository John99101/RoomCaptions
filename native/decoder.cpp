#include "whisper.h"
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <vector>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

int main(int argc, char **argv) {
    if (argc != 3) return 2;
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    auto config = whisper_context_default_params();
    config.use_gpu = false;
    std::unique_ptr<whisper_context, decltype(&whisper_free)> ctx(
        whisper_init_from_file_with_params(argv[1], config), whisper_free);
    if (!ctx || !whisper_is_multilingual(ctx.get())) return 3;
    const int threads = std::clamp(std::atoi(argv[2]), 1, 16);
    std::cout << "READY" << std::endl;
    std::string header;
    while (std::getline(std::cin, header)) {
        std::istringstream meta(header);
        std::string lang, extra;
        int n;
        if (!(meta >> lang >> n) || (meta >> extra) ||
            (lang != "en" && lang != "de") || n <= 0 ||
            n > whisper_n_audio_ctx(ctx.get()) * 320) return 4;
        std::vector<unsigned char> bytes(n * 2);
        if (!std::cin.read(reinterpret_cast<char *>(bytes.data()), bytes.size())) return 5;
        std::vector<float> pcm(n);
        for (int i = 0; i < n; ++i) {
            int v = bytes[2*i] | (bytes[2*i+1] << 8);
            pcm[i] = (v < 32768 ? v : v - 65536) / 32768.0f;
        }
        auto p = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
        p.language = lang.c_str();
        p.n_threads = threads;
        p.no_context = true;
        p.no_timestamps = true;
        p.single_segment = true;
        p.print_progress = false;
        p.print_realtime = false;
        p.print_timestamps = false;
        p.print_special = false;
        p.temperature_inc = 0;
        // Limit encoder work to the supplied speech plus contextual padding.
        p.audio_ctx = std::min(whisper_n_audio_ctx(ctx.get()), std::max(256, n / 320 + 96));
        if (whisper_full(ctx.get(), p, pcm.data(), n) != 0) {
            std::cout << "ERROR" << std::endl;
            continue;
        }
        std::string text;
        for (int s = 0; s < whisper_full_n_segments(ctx.get()); ++s) {
            float sum = 0;
            int count = 0;
            for (int t = 0; t < whisper_full_n_tokens(ctx.get(), s); ++t) {
                if (whisper_full_get_token_id(ctx.get(), s, t) < whisper_token_eot(ctx.get())) {
                    sum += whisper_full_get_token_p(ctx.get(), s, t);
                    ++count;
                }
            }
            if (count) text += (sum / count >= 0.53f)
                ? whisper_full_get_segment_text(ctx.get(), s) : " [unclear]";
        }
        constexpr char hex[] = "0123456789abcdef";
        std::cout << "OK ";
        for (unsigned char c : text) std::cout << hex[c >> 4] << hex[c & 15];
        std::cout << std::endl;
    }
}
