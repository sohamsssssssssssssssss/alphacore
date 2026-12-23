#include "sequencer.hpp"

#include <stdexcept>

JournalData Sequencer::read_journal(const std::string&) { throw std::runtime_error("not implemented"); }
Sequencer::Sequencer(MatchingEngine&, const std::string&, Options) { throw std::runtime_error("not implemented"); }
Sequencer::~Sequencer() = default;
std::uint64_t Sequencer::append(const Order&, RejectReason*) { return 0; }
std::uint64_t Sequencer::append_issued(const Order&, RejectReason*) { return 0; }
bool Sequencer::commit(const Done&, const Idle&) { return false; }
bool Sequencer::cancel_issued_orders(const Idle&) { return false; }
bool Sequencer::snapshot() { return false; }
bool Sequencer::failed() const { return true; }
std::uint64_t Sequencer::last_seq() const { return 0; }
