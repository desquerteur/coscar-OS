#include "crashhandler.h"

#include <csignal>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <ctime>
#include <system_error>

#ifdef _WIN32
#  ifndef NOMINMAX
#    define NOMINMAX
#  endif
#  include <windows.h>
#else
#  include <fcntl.h>
#  include <unistd.h>
#  ifdef __ANDROID__
#    include <dlfcn.h>
#    include <unwind.h>
#  else
#    include <execinfo.h>
#  endif
#endif

namespace {

constexpr int MAX_FRAMES = 64;
constexpr std::uintmax_t MAX_FILE_SIZE = 1024 * 1024;

char g_version[32] = "unknown";

#ifdef _WIN32
HANDLE g_file = INVALID_HANDLE_VALUE;
#else
int g_file = -1;
#endif

// ── Output helpers: no allocation, no locks, no stdio ──────────────────

void writeBytes(const char *data, std::size_t size)
{
#ifdef _WIN32
    DWORD written = 0;
    WriteFile(g_file, data, static_cast<DWORD>(size), &written, nullptr);
#else
    while (size > 0) {
        const ssize_t n = ::write(g_file, data, size);
        if (n <= 0) return;
        data += n;
        size -= static_cast<std::size_t>(n);
    }
#endif
}

void writeText(const char *text)
{
    writeBytes(text, std::strlen(text));
}

void writeNumber(std::uint64_t value, unsigned base = 10, int minDigits = 1)
{
    char buf[24];
    int pos = sizeof(buf);
    do {
        buf[--pos] = "0123456789abcdef"[value % base];
        value /= base;
        --minDigits;
    } while ((value > 0 || minDigits > 0) && pos > 0);
    writeBytes(buf + pos, sizeof(buf) - static_cast<std::size_t>(pos));
}

void writeAddress(const void *address)
{
    writeText("0x");
    writeNumber(reinterpret_cast<std::uintptr_t>(address), 16);
}

// gmtime() may lock or allocate, so the date is worked out by hand
// (days-to-civil conversion for the proleptic Gregorian calendar).
void writeUtcTime()
{
    const std::uint64_t now = static_cast<std::uint64_t>(std::time(nullptr));
    const std::uint64_t secs = now % 86400;
    const std::uint64_t z = now / 86400 + 719468;
    const std::uint64_t era = z / 146097;
    const std::uint64_t doe = z - era * 146097;
    const std::uint64_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    const std::uint64_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    const std::uint64_t mp = (5 * doy + 2) / 153;
    const std::uint64_t month = mp < 10 ? mp + 3 : mp - 9;

    writeNumber(yoe + era * 400 + (month <= 2 ? 1 : 0), 10, 4);
    writeText("-");
    writeNumber(month, 10, 2);
    writeText("-");
    writeNumber(doy - (153 * mp + 2) / 5 + 1, 10, 2);
    writeText(" ");
    writeNumber(secs / 3600, 10, 2);
    writeText(":");
    writeNumber(secs / 60 % 60, 10, 2);
    writeText(":");
    writeNumber(secs % 60, 10, 2);
    writeText(" UTC");
}

void writeHeader(const char *reason)
{
    writeText("\n=== coscar-OS crash (C++ ");
    writeText(g_version);
    writeText(") ");
    writeUtcTime();
    writeText(" ===\n");
    writeText(reason);
}

#ifdef _WIN32

// ── Windows ────────────────────────────────────────────────────────────

void writeFrame(int index, const void *address)
{
    writeText("  #");
    writeNumber(static_cast<std::uint64_t>(index), 10, 2);
    writeText(" ");
    writeAddress(address);

    HMODULE module = nullptr;
    char path[MAX_PATH];
    if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS
                               | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           static_cast<LPCSTR>(address), &module)) {
        const DWORD length = GetModuleFileNameA(module, path, MAX_PATH);
        if (length > 0 && length < MAX_PATH) {
            const char *name = std::strrchr(path, '\\');
            writeText(" ");
            writeText(name ? name + 1 : path);
            writeText("+0x");
            writeNumber(static_cast<std::uint64_t>(static_cast<const char *>(address)
                                                   - reinterpret_cast<const char *>(module)), 16);
        }
    }
    writeText("\n");
}

void writeStack()
{
    void *frames[MAX_FRAMES];
    const int count = CaptureStackBackTrace(0, MAX_FRAMES, frames, nullptr);
    for (int i = 0; i < count; ++i)
        writeFrame(i, frames[i]);
    FlushFileBuffers(g_file);
}

LONG WINAPI onUnhandledException(EXCEPTION_POINTERS *info)
{
    writeHeader("Unhandled exception 0x");
    writeNumber(info->ExceptionRecord->ExceptionCode, 16, 8);
    writeText(" at:\n");
    writeFrame(0, info->ExceptionRecord->ExceptionAddress);
    writeText("Stack:\n");
    writeStack();
    return EXCEPTION_CONTINUE_SEARCH;  // Windows Error Reporting still runs
}

void onAbort(int)
{
    // Returning lets abort() finish the process
    writeHeader("Aborted (qFatal, failed assertion or uncaught C++ exception)\nStack:\n");
    writeStack();
}

#else

// ── Linux, macOS, Android ──────────────────────────────────────────────

constexpr int SIGNALS[] = {SIGSEGV, SIGABRT, SIGBUS, SIGFPE, SIGILL};
constexpr int SIGNAL_COUNT = sizeof(SIGNALS) / sizeof(SIGNALS[0]);
struct sigaction g_previous[SIGNAL_COUNT];

// A stack overflow leaves no room to run the handler on the normal stack
alignas(16) char g_signalStack[64 * 1024];

const char *signalName(int sig)
{
    switch (sig) {
    case SIGSEGV: return "SIGSEGV (invalid memory access)";
    case SIGABRT: return "SIGABRT (qFatal, failed assertion or uncaught C++ exception)";
    case SIGBUS:  return "SIGBUS (bad memory access)";
    case SIGFPE:  return "SIGFPE (arithmetic error)";
    case SIGILL:  return "SIGILL (illegal instruction)";
    default:      return "unknown signal";
    }
}

#ifdef __ANDROID__
// <execinfo.h> needs API 33, the app supports API 30
struct Frames { void *items[MAX_FRAMES]; int count; };

_Unwind_Reason_Code collectFrame(_Unwind_Context *context, void *arg)
{
    auto *frames = static_cast<Frames *>(arg);
    if (frames->count == MAX_FRAMES) return _URC_END_OF_STACK;
    if (const auto ip = _Unwind_GetIP(context))
        frames->items[frames->count++] = reinterpret_cast<void *>(ip);
    return _URC_NO_REASON;
}

void writeStack()
{
    Frames frames{};
    _Unwind_Backtrace(collectFrame, &frames);
    for (int i = 0; i < frames.count; ++i) {
        writeText("  #");
        writeNumber(static_cast<std::uint64_t>(i), 10, 2);
        writeText(" ");
        writeAddress(frames.items[i]);
        Dl_info info{};
        if (dladdr(frames.items[i], &info) && info.dli_fname) {
            writeText(" ");
            writeText(info.dli_fname);
            writeText("+0x");
            writeNumber(static_cast<std::uint64_t>(static_cast<char *>(frames.items[i])
                                                   - static_cast<char *>(info.dli_fbase)), 16);
            if (info.dli_sname) {
                writeText(" ");
                writeText(info.dli_sname);
            }
        }
        writeText("\n");
    }
}
#else
void writeStack()
{
    void *frames[MAX_FRAMES];
    backtrace_symbols_fd(frames, backtrace(frames, MAX_FRAMES), g_file);
}
#endif

void onSignal(int sig, siginfo_t *info, void *)
{
    // Hand the signal back first: a second crash in here then ends the process
    for (int i = 0; i < SIGNAL_COUNT; ++i)
        sigaction(SIGNALS[i], &g_previous[i], nullptr);

    writeHeader(signalName(sig));
    if (sig == SIGSEGV || sig == SIGBUS) {
        writeText(", address ");
        writeAddress(info->si_addr);
    }
    writeText("\nStack:\n");
    writeStack();
    ::fsync(g_file);

    // Delivered once this handler returns, so core dumps and Android
    // tombstones still work and the exit status stays correct
    ::raise(sig);
}

#endif

} // namespace

bool CrashHandler::install(const std::filesystem::path &file, const char *version)
{
    std::strncpy(g_version, version, sizeof(g_version) - 1);

    std::error_code error;
    const std::uintmax_t size = std::filesystem::file_size(file, error);
    if (!error && size > MAX_FILE_SIZE) {
        std::filesystem::path backup = file;
        backup += ".1";
        std::filesystem::rename(file, backup, error);
    }

#ifdef _WIN32
    g_file = CreateFileW(file.c_str(), FILE_APPEND_DATA,
                         FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                         nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (g_file == INVALID_HANDLE_VALUE) return false;

    ULONG reserve = 32 * 1024;  // room to report a stack overflow
    SetThreadStackGuarantee(&reserve);
    SetUnhandledExceptionFilter(onUnhandledException);
    std::signal(SIGABRT, onAbort);
#else
    g_file = ::open(file.c_str(), O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
    if (g_file < 0) return false;

#ifndef __ANDROID__
    // The first call loads libgcc, which must not happen inside the handler
    void *warmUp[1];
    backtrace(warmUp, 1);
#endif

    stack_t stack{};
    stack.ss_sp = g_signalStack;
    stack.ss_size = sizeof(g_signalStack);
    sigaltstack(&stack, nullptr);

    struct sigaction action{};
    action.sa_sigaction = onSignal;
    action.sa_flags = SA_SIGINFO | SA_ONSTACK;
    sigemptyset(&action.sa_mask);
    for (int i = 0; i < SIGNAL_COUNT; ++i)
        sigaction(SIGNALS[i], &action, &g_previous[i]);
#endif
    return true;
}
