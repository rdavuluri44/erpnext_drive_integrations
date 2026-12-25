#include "win/win.h"

#include <bcrypt.h>
#include <commctrl.h>
#include <shellapi.h>
#include <shlobj.h>
#include <werapi.h>

#include <mutex>
#include <thread>
#include <vector>

#include "core/core.h"

extern "C" IMAGE_DOS_HEADER __ImageBase;

namespace wc {

std::wstring Wide(std::string_view s) {
  int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), int(s.size()), nullptr, 0);
  std::wstring out(n, 0);
  MultiByteToWideChar(CP_UTF8, 0, s.data(), int(s.size()), out.data(), n);
  return out;
}

std::string Utf8(std::wstring_view s) {
  int n = WideCharToMultiByte(CP_UTF8, 0, s.data(), int(s.size()), nullptr, 0, nullptr, nullptr);
  std::string out(n, 0);
  WideCharToMultiByte(CP_UTF8, 0, s.data(), int(s.size()), out.data(), n, nullptr, nullptr);
  return out;
}

std::wstring ProgramFolder() {
  std::wstring path(32768, 0);
  path.resize(GetModuleFileNameW(reinterpret_cast<HMODULE>(&__ImageBase), path.data(), DWORD(path.size())));
  return path.substr(0, path.rfind(L'\\'));
}

std::wstring KnownFolder(const GUID& id) {
  PWSTR path = nullptr;
  std::wstring out;
  if (SUCCEEDED(SHGetKnownFolderPath(id, 0, nullptr, &path))) out = path;
  CoTaskMemFree(path);
  return out;
}

std::wstring DownloadsFolder() { return KnownFolder(FOLDERID_Downloads); }
bool Exists(const std::wstring& path) { return GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES; }
void MakeFolders(const std::wstring& path) { SHCreateDirectoryExW(nullptr, path.c_str(), nullptr); }

std::optional<std::string> ReadWhole(const std::wstring& path, size_t most) {
  HANDLE f = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
  if (f == INVALID_HANDLE_VALUE) return std::nullopt;
  LARGE_INTEGER size{};
  std::optional<std::string> out;
  if (GetFileSizeEx(f, &size) && size.QuadPart >= 0 && uint64_t(size.QuadPart) <= most) {
    std::string data(size_t(size.QuadPart), 0);
    DWORD read = 0;
    if (ReadFile(f, data.data(), DWORD(data.size()), &read, nullptr) && read == data.size()) out = std::move(data);
  }
  CloseHandle(f);
  return out;
}

bool WriteWhole(const std::wstring& path, const std::string& text) {
  HANDLE f = CreateFileW(path.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr, CREATE_ALWAYS, 0, nullptr);
  if (f == INVALID_HANDLE_VALUE) return false;
  DWORD written = 0;
  bool ok = WriteFile(f, text.data(), DWORD(text.size()), &written, nullptr) && written == text.size() && FlushFileBuffers(f);
  CloseHandle(f);
  return ok;
}

std::string Today() {
  SYSTEMTIME t;
  GetLocalTime(&t);
  char b[16];
  snprintf(b, sizeof b, "%04d-%02d-%02d", t.wYear, t.wMonth, t.wDay);
  return b;
}

std::string RandomHex(int bytes) {
  std::string raw(bytes, 0), out;
  if (BCryptGenRandom(nullptr, reinterpret_cast<PUCHAR>(raw.data()), ULONG(bytes), BCRYPT_USE_SYSTEM_PREFERRED_RNG) < 0) TerminateProcess(GetCurrentProcess(), 4);
  for (unsigned char c : raw) { out += "0123456789abcdef"[c >> 4]; out += "0123456789abcdef"[c & 15]; }
  SecureZeroMemory(raw.data(), raw.size());
  return out;
}

std::string ComputerName() {
  wchar_t name[256];
  DWORD size = 256;
  return GetComputerNameExW(ComputerNameDnsHostname, name, &size) ? Utf8({name, size}) : "";
}

namespace {
std::mutex g_log_lock;
std::wstring g_log;
}  // namespace

void OpenLog(const std::wstring& folder) {
  std::lock_guard hold(g_log_lock);
  g_log = folder + L"\\app.log";
  WIN32_FILE_ATTRIBUTE_DATA a{};
  if (GetFileAttributesExW(g_log.c_str(), GetFileExInfoStandard, &a) && (a.nFileSizeHigh || a.nFileSizeLow > 1000000))
    MoveFileExW(g_log.c_str(), (g_log + L".1").c_str(), MOVEFILE_REPLACE_EXISTING);
}

void Log(std::string_view line) {
  std::lock_guard hold(g_log_lock);
  if (g_log.empty()) return;
  SYSTEMTIME t;
  GetLocalTime(&t);
  char b[32];
  snprintf(b, sizeof b, "%04d-%02d-%02d %02d:%02d:%02d ", t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute, t.wSecond);
  std::string out = b + std::string(line.substr(0, 1000));
  for (char& c : out) if ((unsigned char)c < 32) c = ' ';
  out += "\r\n";
  HANDLE f = CreateFileW(g_log.c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_ALWAYS, 0, nullptr);
  if (f == INVALID_HANDLE_VALUE) return;
  DWORD n;
  WriteFile(f, out.data(), DWORD(out.size()), &n, nullptr);
  CloseHandle(f);
}

bool MarkForeign(const std::wstring& file) {
  HANDLE f = CreateFileW((file + L":Zone.Identifier").c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, 0, nullptr);
  if (f == INVALID_HANDLE_VALUE) return false;
  static constexpr char kMark[] = "[ZoneTransfer]\r\nZoneId=3\r\n";
  DWORD n = 0;
  bool ok = WriteFile(f, kMark, sizeof kMark - 1, &n, nullptr) && n == sizeof kMark - 1;
  CloseHandle(f);
  return ok;
}

namespace {
void Open(std::wstring what, ULONG say = SEE_MASK_FLAG_NO_UI) {
  // On its own thread: Windows may take a while, and the window must not wait.
  std::thread([what = std::move(what), say] {
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    SHELLEXECUTEINFOW e{sizeof e};
    e.fMask = SEE_MASK_NOASYNC | say;      // never SEE_MASK_NOZONECHECKS
    e.lpFile = what.c_str();
    e.nShow = SW_SHOWNORMAL;
    if (!ShellExecuteExW(&e)) Log("outside: Windows did not open it, " + std::to_string(GetLastError()));
    CoUninitialize();
  }).detach();
}
}  // namespace

void OpenOutside(const std::string& address) {
  if (address.size() > 8000 || !(address.starts_with("https://") || address.starts_with("http://"))) return;
  for (unsigned char c : address) if (c <= 32 || c >= 127 || c == '"') return;
  Open(Wide(address));
}

void OpenBluetoothSettings() { Open(L"ms-settings:bluetooth"); }
void OpenFile(const std::wstring& path) { Open(path, 0); }
void ShowInFolder(const std::wstring& path) {
  std::thread([path] {
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    PIDLIST_ABSOLUTE item = nullptr;
    HRESULT done = SHParseDisplayName(path.c_str(), nullptr, &item, 0, nullptr);
    if (SUCCEEDED(done)) done = SHOpenFolderAndSelectItems(item, 0, nullptr, 0);
    if (FAILED(done)) Log("download: Windows did not show the folder");
    CoTaskMemFree(item);
    CoUninitialize();
  }).detach();
}

void SayCannotStart(const std::wstring& title) {
  TASKDIALOGCONFIG c{sizeof c};
  c.dwFlags = TDF_ALLOW_DIALOG_CANCELLATION;
  c.dwCommonButtons = 0;
  TASKDIALOG_BUTTON close{IDCANCEL, L"Close"};
  c.pButtons = &close;
  c.cButtons = 1;
  c.pszWindowTitle = title.c_str();
  c.pszMainIcon = TD_ERROR_ICON;
  c.pszContent = L"The program could not start. Restart the PC. If it happens again, ask your administrator.";
  TaskDialogIndirect(&c, nullptr, nullptr, nullptr);
}

void RunQuietly(const std::wstring& program, const std::wstring& argument, std::function<void(int)> done) {
  std::thread([=] {
    std::wstring line = L"\"" + program + L"\" " + argument;
    STARTUPINFOW si{sizeof si};
    PROCESS_INFORMATION pi{};
    DWORD code = DWORD(-1);
    if (CreateProcessW(program.c_str(), line.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, nullptr, &si, &pi)) {
      CloseHandle(pi.hThread);
      WaitForSingleObject(pi.hProcess, INFINITE);
      GetExitCodeProcess(pi.hProcess, &code);
      CloseHandle(pi.hProcess);
    }
    done(int(code));
  }).detach();
}

// The engine asks Windows for these when it needs them, so this comes first in every process. What the app starts, the node
// among them, inherits the rest only.
static void ClearVariables() {
  std::vector<std::wstring> names;
  if (wchar_t* all = GetEnvironmentStringsW()) {
    for (const wchar_t* p = all; *p; p += wcslen(p) + 1)
      if (auto name = std::wstring_view(p).substr(0, std::wstring_view(p).find(L'=', 1)); WeakensUs(name)) names.emplace_back(name);
    FreeEnvironmentStringsW(all);
  }
  for (auto& name : names) SetEnvironmentVariableW(name.c_str(), nullptr);
}

void HardenProcess() {
  ClearVariables();
  SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
  SetDllDirectoryW(L"");
  SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
  WerSetFlags(WER_FAULT_REPORTING_FLAG_NOHEAP | WER_FAULT_REPORTING_NO_UI);
}

}  // namespace wc
