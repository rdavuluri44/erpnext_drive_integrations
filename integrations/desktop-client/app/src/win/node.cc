#include "win/node.h"

#include <condition_variable>
#include <deque>
#include <mutex>
#include <thread>
#include <utility>

#include "win/win.h"

namespace wc {

struct Node::Run {
  HANDLE process = nullptr, job = nullptr, in = nullptr, out = nullptr;
  std::string password, token, call_password;
  uint64_t connected_at = 0;
  // The writer has its own thread: a node that does not read must never hold up the window.
  std::mutex lock;
  std::condition_variable wake;
  std::deque<std::string> waiting;
  bool closing = false;

  ~Run() {
    for (HANDLE h : {process, job, out}) if (h) CloseHandle(h);
    for (auto* s : {&password, &token, &call_password}) SecureZeroMemory(s->data(), s->size());
  }

  void Say(std::string line) {
    { std::lock_guard hold(lock); if (waiting.size() < 1000) waiting.push_back(std::move(line)); }
    wake.notify_one();
  }

  void Close() {
    { std::lock_guard hold(lock); closing = true; }
    wake.notify_one();
  }

  void Write() {
    for (;;) {
      std::string line;
      {
        std::unique_lock hold(lock);
        wake.wait(hold, [&] { return closing || !waiting.empty(); });
        if (waiting.empty()) break;
        line = std::move(waiting.front());
        waiting.pop_front();
      }
      line += '\n';
      size_t at = 0;
      while (at < line.size()) {
        DWORD n = 0;
        if (!WriteFile(in, line.data() + at, DWORD(line.size() - at), &n, nullptr)) break;
        at += n;
      }
      SecureZeroMemory(line.data(), line.size());
    }
    CloseHandle(in);
  }
};

Node::Node(Config config, std::wstring program, std::wstring state_dir, Events events)
    : config_(std::move(config)), program_(std::move(program)), state_dir_(std::move(state_dir)), events_(std::move(events)) {}

Node::~Node() {
  *alive_ = false;
  Stop();
}

void Node::Start() {
  auto run = std::make_shared<Run>();
  run->password = RandomHex(32);
  run->token = RandomHex(32);
  run->call_password = RandomHex(32);

  // It inherits its two pipes and an empty stderr, and nothing else of ours: a handle that leaks would keep it alive.
  SECURITY_ATTRIBUTES inherit{sizeof inherit, nullptr, TRUE};
  HANDLE its_in = nullptr, its_out = nullptr;
  bool ok = CreatePipe(&its_in, &run->in, &inherit, 0) && CreatePipe(&run->out, &its_out, &inherit, 0);
  HANDLE none = CreateFileW(L"NUL", GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, &inherit, OPEN_EXISTING, 0, nullptr);
  if (ok) {
    SetHandleInformation(run->in, HANDLE_FLAG_INHERIT, 0);
    SetHandleInformation(run->out, HANDLE_FLAG_INHERIT, 0);
    HANDLE given[] = {its_in, its_out, none};
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(nullptr, 1, 0, &size);
    std::vector<char> room(size);
    STARTUPINFOEXW si{};
    si.StartupInfo.cb = sizeof si;
    si.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    si.StartupInfo.hStdInput = its_in;
    si.StartupInfo.hStdOutput = its_out;
    si.StartupInfo.hStdError = none;
    si.lpAttributeList = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(room.data());
    std::wstring line = L"\"" + program_ + L"\"", folder = program_.substr(0, program_.rfind(L'\\'));
    PROCESS_INFORMATION pi{};
    ok = InitializeProcThreadAttributeList(si.lpAttributeList, 1, 0, &size) &&
         UpdateProcThreadAttribute(si.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, given, sizeof given, nullptr, nullptr) &&
         CreateProcessW(program_.c_str(), line.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW | CREATE_SUSPENDED | EXTENDED_STARTUPINFO_PRESENT, nullptr,
                        folder.c_str(), &si.StartupInfo, &pi);
    if (ok) {
      run->process = pi.hProcess;
      // When this program ends in any way, Windows ends the node too.
      run->job = CreateJobObjectW(nullptr, nullptr);
      JOBOBJECT_EXTENDED_LIMIT_INFORMATION limit{};
      limit.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
      SetInformationJobObject(run->job, JobObjectExtendedLimitInformation, &limit, sizeof limit);
      AssignProcessToJobObject(run->job, pi.hProcess);
      ResumeThread(pi.hThread);
      CloseHandle(pi.hThread);
    }
    DeleteProcThreadAttributeList(si.lpAttributeList);
  }
  for (HANDLE h : {its_in, its_out, none}) if (h && h != INVALID_HANDLE_VALUE) CloseHandle(h);
  if (!ok) {
    Log("node: did not start, " + std::to_string(GetLastError()));
    if (run->in) CloseHandle(run->in);
    events_.ended(RestartPause(failures_++));
    return;
  }
  run_ = run;
  run->Say(NodeHello(config_, {run->password, run->token, run->call_password, Utf8(state_dir_), ComputerName(), Utf8(DownloadsFolder())}));
  std::thread([run] { run->Write(); }).detach();

  auto post = [this, alive = alive_, to_window = events_.post](std::function<void()> act) {
    to_window([alive, act = std::move(act)] { if (*alive) act(); });
  };
  std::thread([this, run, post] {
    std::string kept;
    char block[8192];
    DWORD n = 0;
    bool skipping = false;   // the rest of a line that is too long
    while (ReadFile(run->out, block, sizeof block, &n, nullptr) && n) {
      kept.append(block, n);
      size_t end;
      while ((end = kept.find('\n')) != kept.npos) {
        std::string line = kept.substr(0, end);
        kept.erase(0, end + 1);
        if (!skipping) post([this, run, line] { Line(run, line); });
        skipping = false;
      }
      if (kept.size() > 64 * 1024) { kept.clear(); skipping = true; }
    }
    // Its door is closed or it has ended; without a door it is of no use.
    if (WaitForSingleObject(run->process, 3000) != WAIT_OBJECT_0) TerminateProcess(run->process, 1);
    post([this, run] { Ended(run); });
  }).detach();
}

void Node::Line(std::shared_ptr<Run> run, const std::string& line) {
  if (run != run_) return;
  auto says = ParseNodeLine(line);
  if (says.what == NodeSays::kOther) return;
  if (says.what == NodeSays::kPorts) {
    events_.proxy(says.proxy, run->password);
    events_.helper(says.helper, run->token);
    events_.calls(says.calls, run->call_password);
    return;
  }
  if (says.what == NodeSays::kState && says.state == "connected" && !run->connected_at) run->connected_at = GetTickCount64();
  events_.says(says);
}

void Node::Ended(std::shared_ptr<Run> run) {
  if (run != run_) return;
  run->Close();
  run_ = nullptr;
  // At once: another program could take the port over and be offered the password.
  events_.proxy(0, "");
  events_.helper(0, "");
  events_.calls(0, "");
  if (run->connected_at && GetTickCount64() - run->connected_at > 60000) failures_ = 0;
  Log("node: ended by itself");
  events_.ended(RestartPause(failures_++));
}

std::string Node::SignedOut() {
  if (!run_) return "";
  auto message = Json::Object().Set("t", "signed_out");
  if (!config_.call_server.empty()) {
    SecureZeroMemory(run_->call_password.data(), run_->call_password.size());
    message.Set("call_password", run_->call_password = RandomHex(32));
  }
  Send(message);
  return config_.call_server.empty() ? "" : run_->call_password;
}

void Node::Send(const Json& message) { if (run_) run_->Say(message.Write()); }

void Node::Stop() {
  auto run = std::exchange(run_, nullptr);
  if (!run) return;
  events_.proxy(0, "");
  events_.helper(0, "");
  events_.calls(0, "");
  run->Close();
  if (WaitForSingleObject(run->process, 3000) != WAIT_OBJECT_0) TerminateProcess(run->process, 1);
}

}  // namespace wc
