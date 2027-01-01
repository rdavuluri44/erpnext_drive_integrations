// Stands in for update.exe (it says yes to "apply" when it was asked for an answer): notes each call in update.log beside it. "apply" with update.no beside it says no at once, with the number
// in that file or 1, and with update.held it says after 3.5 seconds that a file is in use; with update.late it says yes after 6 seconds, with update.silent never anything; "check" ends with the number in update.end, if there is one.
// After its yes it notes "yes", waits as the real one does for the app to end, and notes "switched". The check itself starts the app again.
#include <windows.h>

#include <string>

std::wstring folder(MAX_PATH, 0);
bool there(const wchar_t* name) { return GetFileAttributesW((folder + name).c_str()) != INVALID_FILE_ATTRIBUTES; }
void note(const std::string& line) {
  DWORD w;
  HANDLE f = CreateFileW((folder + L"update.log").c_str(), FILE_APPEND_DATA, FILE_SHARE_READ, nullptr, OPEN_ALWAYS, 0, nullptr);
  WriteFile(f, line.data(), DWORD(line.size()), &w, nullptr);
  CloseHandle(f);
}
int number(const wchar_t* name, int other) {
  char text[8] = "";
  DWORD w = 0;
  HANDLE f = CreateFileW((folder + name).c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
  if (f != INVALID_HANDLE_VALUE) {
    ReadFile(f, text, 7, &w, nullptr);
    CloseHandle(f);
  }
  return w ? std::stoi(text) : other;
}

int wmain(int count, wchar_t** words) {
  std::wstring asked = count > 1 ? words[1] : L"";
  folder.resize(GetModuleFileNameW(nullptr, folder.data(), MAX_PATH));
  folder.resize(folder.find_last_of(L'\\') + 1);
  note(asked == L"apply" ? "apply\n" : asked == L"check" ? "check\n" : "other\n");
  if (asked == L"check") return number(L"update.end", 0);
  if (asked != L"apply") return 0;
  if (there(L"update.no")) return number(L"update.no", 1);
  if (there(L"update.held")) {
    Sleep(3500);
    return 13;
  }
  if (there(L"update.silent")) Sleep(180000);
  if (there(L"update.late")) Sleep(6000);
  if (GetEnvironmentVariableW(L"WC_UPDATE_ANSWER", nullptr, 0)) {
    const char yes[] = "{\"result\":\"yes\"}\n";
    DWORD w;
    if (!WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), yes, sizeof yes - 1, &w, nullptr)) return 1;
    note("yes\n");
  }
  Sleep(9000);
  note("switched\n");
  return 0;
}
