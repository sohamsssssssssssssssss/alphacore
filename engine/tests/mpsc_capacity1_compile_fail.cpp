// Must NOT compile (checked in CI): with one slot, push() on a full queue overwrites it and pop() then
// fails forever.
#include "mpsc_queue.hpp"

MpscQueue<int, 1> queue;
