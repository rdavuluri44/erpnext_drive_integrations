// Stands in for update.exe (it says yes to "apply" when it was asked for an answer): notes each call in update.log beside it. "apply" with update.no beside it says no at once, as when
// nothing is ready, and with update.held it says after 3.5 seconds that a file is in use; "check" ends with the number in update.end, if there is one; otherwise it waits, as the real one does for the app to end. The check itself starts the app again.
#include <windows.h>

#include <string>

int wmain(int count, wchar_t** words) {
  std::wstring asked = count > 1 ? words[1] : L"", folder(MAX_PATH, 0);
  folder.resize(GetModuleFileNameW(nullptr, folder.data(), MAX_PATH));
  folder.resize(folder.find_last_of(L'\\') + 1);
  HANDLE f = CreateFileW((folder + L"update.log").c_str(), FILE_APPEND_DATA, FILE_SHARE_READ, nullptr, OPEN_ALWAYS, 0, nullptr);
  std::string line = asked == L"apply" ? "apply\n" : asked == L"check" ? "check\n" : "other\n";
  DWORD w;
  WriteFile(f, line.data(), DWORD(line.size()), &w, nullptr);
  CloseHandle(f);
  if (asked == L"check") {
    char end[8] = "0";
    HANDLE e = CreateFileW((folder + L"update.end").c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
    if (e != INVALID_HANDLE_VALUE) {
      ReadFile(e, end, 7, &w, nullptr);
      CloseHandle(e);
    }
    return std::stoi(end);
  }
  if (asked != L"apply") return 0;
  if (GetFileAttributesW((folder + L"update.no").c_str()) != INVALID_FILE_ATTRIBUTES) return 1;
  if (GetFileAttributesW((folder + L"update.held").c_str()) != INVALID_FILE_ATTRIBUTES) {
    Sleep(3500);
    return 13;
  }
  if (GetEnvironmentVariableW(L"WC_UPDATE_ANSWER", nullptr, 0)) {
    const char yes[] = "{\"result\":\"yes\"}\n";
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), yes, sizeof yes - 1, &w, nullptr);
  }
  Sleep(9000);
  return 0;
}
