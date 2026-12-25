// Starts wc-node.exe and speaks CONTRACT.md section 1 with it. Secrets only on its stdin, new at every start.
#pragma once
#include <windows.h>

#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "core/core.h"

namespace wc {

class Node {
 public:
  struct Events {
    std::function<void(std::function<void()>)> post;  // runs something on the window's thread
    std::function<void(int port, const std::string& password)> proxy;            // port 0: do not use it any more
    std::function<void(int port, const std::string& token)> helper;              // the same
    std::function<void(int port, const std::string& password)> calls;            // the same, for calls
    std::function<void(const NodeSays&)> says;
    std::function<void(int seconds)> ended;           // it ended; start it again after so many seconds
  };
  Node(Config config, std::wstring program, std::wstring state_dir, Events events);
  ~Node();

  // All on the window's thread.
  void Start();
  void Send(const Json& message);
  // The person left. Calls get another password, and only pages made from now on may have it: the answer, "" without a node.
  std::string SignedOut();
  // Ends it by closing its stdin, and waits a little for it.
  void Stop();

 private:
  struct Run;
  void Line(std::shared_ptr<Run> run, const std::string& line);
  void Ended(std::shared_ptr<Run> run);

  Config config_;
  std::wstring program_, state_dir_;
  Events events_;
  std::shared_ptr<Run> run_;
  int failures_ = 0;
  std::shared_ptr<bool> alive_ = std::make_shared<bool>(true);
};

}  // namespace wc
