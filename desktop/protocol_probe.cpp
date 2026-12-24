#include "keyboard/config_payload.h"
#include "keyboard/config_receiver.h"
#include <iostream>
#include <array>
#include <fcntl.h>
#include <io.h>
using namespace ai_keyboard;
// Any argument: accept every valid config, not only eight host actions.
int main(int argc,char**){
  _setmode(_fileno(stdin), _O_BINARY);
  ConfigReceiver rx;
  std::array<std::uint8_t,64> packet{};
  bool complete=false;
  while(std::cin.read(reinterpret_cast<char*>(packet.data()),64)){
    auto result=rx.receive(packet.data(),packet.size());
    if(complete) return 1;
    if(result.status==ConfigReceiveStatus::Pending) continue;
    if(result.status!=ConfigReceiveStatus::Complete) return 2;
    auto parsed=parse_config_payload(result.json);
    if(parsed.status!=ConfigParseStatus::Ok) return 3;
    for(int i=0;argc<2&&i<8;++i){
      auto &a=parsed.config.keymap.action_for(static_cast<InputId>(i));
      if(a.kind!=ActionKind::HostAction || a.host_action.size()!=48) return 4;
    }
    complete=true;
  }
  return complete?0:5;
}
