// Stands in for wc-node.exe: passes the app's lines to the check and the check's lines to the app (a socket on this PC,
// WC_CHECK_PORT). The line "end" ends it. It also ends when its stdin does, as the real one.
#include <winsock2.h>
#include <windows.h>

#include <cstdlib>
#include <string>
#include <thread>

int main() {
  char port[16] = "";
  GetEnvironmentVariableA("WC_CHECK_PORT", port, sizeof port);
  WSADATA d;
  if (WSAStartup(MAKEWORD(2, 2), &d)) return 1;
  SOCKET s = socket(AF_INET, SOCK_STREAM, 0);
  sockaddr_in a{};
  a.sin_family = AF_INET;
  a.sin_port = htons(u_short(atoi(port)));
  a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  if (connect(s, reinterpret_cast<sockaddr*>(&a), sizeof a)) return 1;
  std::thread([s] {
    std::string kept;
    char b[4096];
    for (int n; (n = recv(s, b, sizeof b, 0)) > 0;) {
      kept.append(b, size_t(n));
      for (size_t end; (end = kept.find('\n')) != kept.npos; kept.erase(0, end + 1)) {
        auto line = kept.substr(0, end + 1);
        if (line == "end\n") ExitProcess(1);
        DWORD w;
        WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), line.data(), DWORD(line.size()), &w, nullptr);
      }
    }
  }).detach();
  char b[4096];
  DWORD n;
  while (ReadFile(GetStdHandle(STD_INPUT_HANDLE), b, sizeof b, &n, nullptr) && n) send(s, b, int(n), 0);
  static constexpr char kOver[] = "{\"t\":\"stdin closed\"}\n";
  send(s, kOver, sizeof kOver - 1, 0);
  shutdown(s, SD_SEND);
  Sleep(100);
  ExitProcess(0);
}
