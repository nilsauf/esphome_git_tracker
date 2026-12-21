"""Read the running native firmware through the ESPHome API."""

import asyncio
import shutil
import socket
import subprocess

import aioesphomeapi as api

from support import CompilerTestCase, PROJECT


async def read_sensors(port):
    """Wait for startup and the initial state of every API text sensor."""
    async with asyncio.timeout(15):
        while True:
            client = api.APIClient("127.0.0.1", port)
            try:
                await client.connect(login=True)
                break
            except api.APIConnectionError:
                await asyncio.sleep(0.1)
        try:
            entities, _ = await client.list_entities_services()
            sensors = [e for e in entities if isinstance(e, api.TextSensorInfo)]
            pending = {e.key for e in sensors}
            values = {}
            ready = asyncio.Event()

            def receive(state):
                if isinstance(state, api.TextSensorState) and state.key in pending:
                    values[state.key] = state.state
                    pending.remove(state.key)
                    if not pending:
                        ready.set()

            if pending:
                client.subscribe_states(receive)
                await ready.wait()
            return [(e.name, e.entity_category, values[e.key]) for e in sensors]
        finally:
            await client.disconnect()


class HostApiTest(CompilerTestCase):
    def test_host_api_reports_actual_commits(self):
        plugin = self.root / "plugin"
        shutil.copytree(PROJECT / "components", plugin / "components")
        component_sha = self.commit(plugin)
        remote, remote_sha = self.component_repo("remote_driver")
        local, local_sha = self.component_repo("local_driver")
        (local / "common.yaml").write_text("# modified")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        external = f"""\
  - source: {{type: git, url: "{remote.as_uri()}", ref: main}}
    components: [remote_driver]
  - source: local_driver/components
    components: [local_driver]
"""
        _, log = self.generate(external + self.packages + f"""\
api:
  port: {port}
git_tracker:
  track:
    self: true
    local_repositories: true
text_sensor:
  - platform: git_tracker
    source: {{url: "{self.heating.as_uri()}", ref: main}}
    name: My Heating
    filters:
      - lambda: return x.substr(0, 5);
""", source=f'{{type: git, url: "{plugin.as_uri()}", ref: main}}', build=True)
        program = self.root / "data/build/auto-test/.pioenvs/auto-test/program"
        boot = self.root / "boot.log"
        with boot.open("w") as stream, subprocess.Popen(
            [program], cwd=self.root, stdout=stream, stderr=subprocess.STDOUT
        ) as device:
            try:
                sensors = asyncio.run(read_sensors(port))
            finally:
                device.terminate()
                try:
                    device.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    device.kill()
        for output in (log, boot.read_text()):
            self.assertIn(f"Git Tracker [External] (remote_driver Git-Commit) = {remote_sha}  [remote_driver@main]", output)
            self.assertIn(f"Git Tracker [Local] (local_driver Git-Commit) = {local_sha}  [local_driver@main, dirty]", output)
        diagnostic = api.EntityCategory.DIAGNOSTIC
        self.assertCountEqual(sensors, [
            ("base Git-Commit", diagnostic, self.current),
            ("My Heating", diagnostic, self.heating_sha[:5]),
            ("plugin Git-Commit", diagnostic, component_sha),
            ("remote_driver Git-Commit", diagnostic, remote_sha),
            ("local_driver Git-Commit", diagnostic, local_sha),
        ])
