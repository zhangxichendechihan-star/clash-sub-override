import json
import shutil
import subprocess
import unittest

from clash_sub_override.cli import AppError, parse_proxies, render_script, select_and_rename


SAMPLE = """\
proxies:
  - name: 香港 01
    type: ss
    server: hk.example.com
    port: 443
    cipher: aes-128-gcm
    password: secret
  - name: 美国 01
    type: trojan
    server: us.example.com
    port: 443
    password: secret2
    sni: us.example.com
"""


class CliTests(unittest.TestCase):
    def test_parse_filter_and_prefix(self):
        proxies = parse_proxies(SAMPLE.encode())
        selected = select_and_rename(
            proxies,
            prefix="[备用] ",
            include=None,
            exclude=__import__("re").compile("美国"),
        )
        self.assertEqual([item["name"] for item in selected], ["[备用] 香港 01"])
        self.assertEqual(selected[0]["server"], "hk.example.com")

    def test_duplicate_names_are_rejected(self):
        raw = b"proxies:\n  - {name: same, type: ss}\n  - {name: same, type: ss}\n"
        with self.assertRaises(AppError):
            parse_proxies(raw)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for JavaScript test")
    def test_generated_script_is_valid_and_idempotent(self):
        proxies = parse_proxies(SAMPLE.encode())
        script = render_script(proxies, "🚀 节点选择")
        config = {
            "proxies": [{"name": "DIRECT", "type": "direct"}],
            "proxy-groups": [{"name": "🚀 节点选择", "type": "select", "proxies": ["DIRECT"]}],
        }
        harness = (
            script
            + "\n"
            + f"let config = {json.dumps(config, ensure_ascii=False)};\n"
            + "config = main(config);\n"
            + "config = main(config);\n"
            + "console.log(JSON.stringify(config));\n"
        )
        result = subprocess.run(
            ["node", "-e", harness],
            check=True,
            capture_output=True,
            text=True,
        )
        output = json.loads(result.stdout)
        self.assertEqual(len(output["proxies"]), 3)
        self.assertEqual(
            output["proxy-groups"][0]["proxies"],
            ["DIRECT", "香港 01", "美国 01"],
        )


if __name__ == "__main__":
    unittest.main()
