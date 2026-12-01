import json
import os
import sys
import unittest
from unittest.mock import call, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "src")]

import views.network_fix as network_fix  # noqa: E402


class NetworkFixReadOnlyTests(unittest.TestCase):
    def test_adapter_probe_uses_only_read_commands(self):
        payload = json.dumps({
            "Name": "Ethernet",
            "InterfaceDescription": "USB Gigabit Ethernet",
            "IPv4Addresses": ["192.0.2.10"],
            "PrefixLengths": [24],
            "Gateways": [],
        })
        with patch.object(network_fix, "_is_windows", return_value=True), \
                patch.object(network_fix, "_run_cmd", return_value=(True, payload)) as run:
            adapters = network_fix._get_ethernet_adapters()

        self.assertEqual(adapters[0]["Name"], "Ethernet")
        command = run.call_args.args[0][-1]
        self.assertIn("Get-NetIPConfiguration", command)
        for forbidden in ("New-NetIPAddress", "Set-NetIPAddress", "New-NetRoute",
                          "Set-DnsClientServerAddress"):
            self.assertNotIn(forbidden, command)

    def test_diagnosis_probes_local_services_and_handles_discovery_error(self):
        adapter = {
            "Name": "Ethernet",
            "IPv4Addresses": ["192.0.2.10"],
            "PrefixLengths": [24],
        }
        with patch.object(network_fix, "_get_ethernet_adapters", return_value=[adapter]), \
                patch.object(network_fix, "_check_port", return_value=(True, "open")) as port, \
                patch.object(network_fix, "_bridge_health", return_value=(True, "healthy")), \
                patch.object(network_fix, "discover_gateways",
                             side_effect=OSError("network unavailable")) as discovery:
            result = network_fix._diagnose()

        self.assertEqual(port.call_args_list, [
            call("127.0.0.1", network_fix.BROKER_PORT),
            call("127.0.0.1", network_fix.BRIDGE_PORT),
        ])
        discovery.assert_called_once_with(
            candidates=[{"iface": "Ethernet", "ip": "192.0.2.10", "prefix": 24}],
            timeout_s=2.0)
        self.assertEqual(result["gateways"], [])
        self.assertEqual(result["discovery_error"], "network unavailable")

    def test_health_check_rejects_non_object_json(self):
        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return b"[]"

        with patch.object(network_fix, "urlopen", return_value=Response()):
            self.assertEqual(network_fix._bridge_health(),
                             (False, "پاسخ پل سالم نیست"))


if __name__ == "__main__":
    unittest.main()
