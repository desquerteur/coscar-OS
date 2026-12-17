#ifndef CRASHHANDLER_H
#define CRASHHANDLER_H

#include <filesystem>

// Writes a stack trace to a file when the process dies from a native crash
// (segfault, abort, qFatal, unhandled Windows exception).
//
// Free of Qt on purpose: nothing here may allocate or lock once a crash has
// happened, and Qt does both.
namespace CrashHandler {

// Opens `file` for appending and installs the handlers. `version` is printed in
// every report so that its addresses can be matched to a build.
// Returns false if the file could not be opened; no handler is installed then.
bool install(const std::filesystem::path &file, const char *version);

} // namespace CrashHandler

#endif // CRASHHANDLER_H
