#pragma once
#include "esphome/core/component.h"
#include "esphome/components/text_sensor/text_sensor.h"

namespace esphome::package_commit {
class PackageCommitSensor final : public text_sensor::TextSensor, public Component {
 public:
  void set_commit(const char *commit) { this->commit_ = commit; }
  void setup() override { this->publish_state(this->commit_); }

 protected:
  const char *commit_{""};
};
}  // namespace esphome::package_commit
