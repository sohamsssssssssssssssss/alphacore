#pragma once
// Hand-made ITCH 5.0 messages for the tests. Offsets follow the spec (engine/ITCH50.md); no NASDAQ data.
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>

#include "itch50/itch50.hpp"

namespace msg {

inline std::string be(std::uint64_t value, int bytes) {
    std::string out(bytes, '\0');
    for (int i = bytes - 1; i >= 0; --i, value >>= 8) out[i] = static_cast<char>(value & 0xff);
    return out;
}
inline std::string stock(const char* name) {
    std::string out(name);
    out.resize(8, ' ');
    return out;
}
inline std::string header(char type, std::uint16_t locate, std::uint64_t ts) {
    return std::string(1, type) + be(locate, 2) + be(0, 2) + be(ts, 6);
}
inline std::string directory(std::uint16_t locate, const char* name, char authenticity = 'P') {
    std::string out = header('R', locate, 0) + stock(name) + std::string(20, ' ');
    out[29] = authenticity;
    return out;
}
inline std::string action(std::uint16_t locate, std::uint64_t ts, char state) {
    return header('H', locate, ts) + stock("X") + state + std::string(5, ' ');
}
inline std::string cross(std::uint16_t locate, std::uint64_t ts, char kind) {
    return header('Q', locate, ts) + be(100, 8) + stock("X") + be(1000, 4) + be(1, 8) + kind;
}
inline std::string add(std::uint16_t locate, std::uint64_t ts, std::uint64_t ref, char side, std::uint32_t shares,
                       std::uint32_t price, char type = 'A') {
    std::string out = header(type, locate, ts) + be(ref, 8) + side + be(shares, 4) + stock("X") + be(price, 4);
    if (type == 'F') out += "MPID";
    return out;
}
inline std::string executed(std::uint16_t locate, std::uint64_t ts, std::uint64_t ref, std::uint32_t shares) {
    return header('E', locate, ts) + be(ref, 8) + be(shares, 4) + be(1, 8);
}
inline std::string executed_price(std::uint16_t locate, std::uint64_t ts, std::uint64_t ref, std::uint32_t shares,
                                  char printable) {
    return header('C', locate, ts) + be(ref, 8) + be(shares, 4) + be(1, 8) + printable + be(1000, 4);
}
inline std::string cancel(std::uint16_t locate, std::uint64_t ts, std::uint64_t ref, std::uint32_t shares) {
    return header('X', locate, ts) + be(ref, 8) + be(shares, 4);
}
inline std::string del(std::uint16_t locate, std::uint64_t ts, std::uint64_t ref) {
    return header('D', locate, ts) + be(ref, 8);
}
inline std::string replace(std::uint16_t locate, std::uint64_t ts, std::uint64_t old_ref, std::uint64_t new_ref,
                           std::uint32_t shares, std::uint32_t price) {
    return header('U', locate, ts) + be(old_ref, 8) + be(new_ref, 8) + be(shares, 4) + be(price, 4);
}

// BinaryFILE framing: 2-byte length before each message, zero length at the end.
inline std::string framed(const std::string& m) { return be(m.size(), 2) + m; }
inline const std::string kEnd = be(0, 2);

inline bool run(const std::string& bytes, itch50::Checker& checker, std::string& error) {
    std::FILE* in = std::tmpfile();
    std::fwrite(bytes.data(), 1, bytes.size(), in);
    std::rewind(in);
    const bool ok = itch50::read_stream(in, checker, error);
    std::fclose(in);
    return ok;
}

}  // namespace msg
