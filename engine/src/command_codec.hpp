#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

#include "flat_price_map.hpp"

// The journal / replication payload for one engine command (CANCEL_MODIFY_SPEC.md section 11).
namespace command_codec {

std::vector<std::uint8_t> encode(const Order& command);
// False, leaving `command` untouched, for anything but a well-formed payload of a known version.
bool decode(const std::uint8_t* data, std::size_t len, Order& command);

}  // namespace command_codec
