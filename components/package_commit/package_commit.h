#pragma once
#include "esphome/core/component.h"
#include "esphome/core/log.h"
#include "esphome/components/text_sensor/text_sensor.h"

namespace esphome::package_commit {
class PackageCommitSensor final : public text_sensor::TextSensor, public Component {
 public:
  using LogVersions = void (*)();

  void set_commit(const char *commit) { this->commit_ = commit; }
  void set_log_versions(LogVersions callback) { this->log_versions_ = callback; }
  void setup() override { this->publish_state(this->commit_); }
  void dump_config() override {
    if (this->log_versions_ != nullptr)
      this->log_versions_();
  }

 protected:
  const char *commit_{""};
  LogVersions log_versions_{nullptr};
};
}  // namespace esphome::package_commit
