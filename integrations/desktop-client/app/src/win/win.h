// Small helpers around Windows itself. No CEF here.
#pragma once
#include <windows.h>

#include <functional>
#include <optional>
#include <string>
#include <string_view>

namespace wc {

std::wstring Wide(std::string_view utf8);
std::string Utf8(std::wstring_view wide);

std::wstring ProgramFolder();   // where wc.dll is
std::wstring KnownFolder(const GUID& id);
std::wstring DownloadsFolder();
bool Exists(const std::wstring& path);
void MakeFolders(const std::wstring& path);
// Nothing when it is missing or larger than `most`.
std::optional<std::string> ReadWhole(const std::wstring& path, size_t most);
bool WriteWhole(const std::wstring& path, const std::string& text);
std::string Today();            // "2026-12-24", this PC's date
std::string RandomHex(int bytes);
std::string ComputerName();

// Errors go here and not to the screen. Never an address's query, a password, a key, a person or page text.
void OpenLog(const std::wstring& folder);
void Log(std::string_view line);

// Windows' mark for files that came from another computer. Office's protected view and Windows' warning before a
// program is started depend on it. The address is left out: it can hold private parts.
bool MarkForeign(const std::wstring& file);

// Opens a web address in the person's own browser, or one of Windows' own settings pages.
void OpenOutside(const std::string& address);
void OpenBluetoothSettings();
// A file the person downloaded: Windows sees its mark and asks where it must. Only for the person's own click.
void OpenFile(const std::wstring& path);
void ShowInFolder(const std::wstring& path);

// Windows' own message box when the engine cannot start.
void SayCannotStart(const std::wstring& title);

// Runs a program of ours without a window; calls back on another thread with its exit code (-1: not started).
void RunQuietly(const std::wstring& program, const std::wstring& argument, std::function<void(int)> done);

enum class Bluetooth { kUnknown, kOn, kOff, kNone };
Bluetooth ReadBluetooth();      // may take a second: never on the window's thread

// Before anything is loaded: no program file from the current folder, no crash report to Microsoft with our memory in it.
void HardenProcess();

}  // namespace wc
