#include "win/win.h"

#include <winrt/Windows.Devices.Radios.h>
#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.Foundation.h>

namespace wc {

Bluetooth ReadBluetooth() {
  using namespace winrt::Windows::Devices::Radios;
  try {
    winrt::init_apartment();
    auto found = Bluetooth::kNone;
    auto asked = Radio::GetRadiosAsync();
    if (asked.wait_for(std::chrono::seconds(5)) != winrt::Windows::Foundation::AsyncStatus::Completed) return Bluetooth::kUnknown;
    for (auto const& radio : asked.GetResults()) {
      if (radio.Kind() != RadioKind::Bluetooth) continue;
      if (radio.State() == RadioState::On) return Bluetooth::kOn;
      found = radio.State() == RadioState::Unknown ? Bluetooth::kUnknown : Bluetooth::kOff;
    }
    return found;
  } catch (...) {
    return Bluetooth::kUnknown;
  }
}

}  // namespace wc
