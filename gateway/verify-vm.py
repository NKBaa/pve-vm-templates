import base64
import hashlib
import json
import os
import pathlib
import socket
import sys
import time


def request(command, arguments=None):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(180)
        conn.connect('/tmp/gateway-agent.sock')
        conn.sendall((json.dumps({'execute': command, 'arguments': arguments or {}}) + '\n').encode())
        with conn.makefile('rb') as stream:
            while True:
                result = json.loads(stream.readline())
                if 'error' in result:
                    raise RuntimeError(result)
                if 'return' in result:
                    return result['return']


def execute(program, data=b'', expected=0):
    proc = request('guest-exec', {'path': '/usr/bin/python3', 'arg': ['-c', program],
                   'input-data': base64.b64encode(data).decode(), 'capture-output': True})
    for _ in range(180):
        result = request('guest-exec-status', {'pid': proc['pid']})
        if result.get('exited'):
            output = base64.b64decode(result.get('out-data', '')).decode()
            error = base64.b64decode(result.get('err-data', '')).decode()
            if result.get('exitcode') != expected:
                raise RuntimeError({'result': result, 'stdout': output, 'stderr': error})
            return output
        time.sleep(1)
    raise RuntimeError('Guest command timeout')


for _ in range(360):
    try:
        request('guest-ping')
        status = json.loads(execute("import subprocess; print(subprocess.check_output(['/usr/local/bin/idc-gateway','status']).decode())"))
        if status.get('active'):
            break
    except (OSError, ValueError, RuntimeError):
        pass
    time.sleep(2)
else:
    raise RuntimeError('Gateway did not boot with active Caddy')

version = os.environ['GATEWAY_VERSION']
report = pathlib.Path('verification.json')
if sys.argv[1] == 'template':
    assert status['version'] == version and status['routes'] == 0, status
    execute("""
import json, os, pathlib, subprocess
store = pathlib.Path('/var/lib/caddy/.local/share/caddy')
for directory in (store, *store.parents[:3]):
    assert directory.owner() == 'caddy' and directory.group() == 'caddy', directory
root_cert = store / 'pki/authorities/local/root.crt'
assert not root_cert.exists()
os.chown(store, 0, 0)
snapshot = {'revision': 1, 'routes': [{'domain': 'release.gateway.test', 'address': '10.0.0.2', 'port': 80}]}
result = json.loads(subprocess.check_output(['/usr/local/bin/idc-gateway', 'apply'], input=json.dumps(snapshot).encode()))
assert result['active'] and result['routes'] == 1 and result['revision'] == 1, result
assert root_cert.is_file() and root_cert.owner() == 'caddy'
""")
    checks = json.loads(report.read_text())
    checks.update(templateBoot=True, caddyStorageRecovery=True, httpsConfigReload=True)
    report.write_text(json.dumps(checks, indent=2))
    print(report.read_text())
    sys.exit(0)

source = pathlib.Path('gateway/upgrade.py').read_text()
binary = pathlib.Path('idc-gateway').read_bytes()
spec = {'jobId': 'release-failure', 'version': version, 'supportedVersions': ['0.1.0', '0.1.1', '0.2.0', '0.3.0', '0.3.1', '0.3.2', version],
        'binarySha256': hashlib.sha256(binary).hexdigest()}
execute("import pathlib;p=pathlib.Path('/var/lib/caddy/.local/share/caddy/idc-upgrade-proof');p.parent.mkdir(parents=True,exist_ok=True);p.write_text('certificate-store-preserved')")
wrapper = "import sys,json;sys.argv=['upgrade'," + repr(json.dumps(spec)) + "];ns={'__name__':'upgrade_test'};exec(" + repr(source) + ",ns);"
inject = "original=ns['attest'];calls=[0]\ndef injected(path):\n calls[0]+=1\n if calls[0]==3: raise RuntimeError('injected post-install failure')\n return original(path)\nns['attest']=injected\nns['main']()"
failed = execute(wrapper + 'exec(' + repr(inject) + ')', base64.b64encode(binary), expected=1)
assert json.loads(failed)['code'] == 'GATEWAY_UPGRADE_FAILED', failed
assert json.loads(execute("import subprocess;print(subprocess.check_output(['/usr/local/bin/idc-gateway','status']).decode())"))['version'] == status['version']
spec['jobId'] = 'release-success'


def upgrade():
    program = "import sys;sys.argv=['upgrade'," + repr(json.dumps(spec)) + "];exec(" + repr(source) + ')'
    return json.loads(execute(program, base64.b64encode(binary)))


assert upgrade()['version'] == version
assert upgrade()['replayed'] is True
execute("import pathlib,json;p=pathlib.Path('/usr/local/bin/.idc-gateway-upgrade.json');s=json.loads(p.read_text());s['phase']='installing';p.write_text(json.dumps(s))")
spec['jobId'] = 'release-interrupted'
assert upgrade()['version'] == version
assert execute("import pathlib;print(pathlib.Path('/var/lib/caddy/.local/share/caddy/idc-upgrade-proof').read_text())").strip() == 'certificate-store-preserved'
execute("""
import os, pathlib, subprocess
store = pathlib.Path('/var/lib/caddy/.local/share/caddy')
for directory in (store, *store.parents[:3]):
    subprocess.run(['/usr/bin/install', '-d', '-o', 'caddy', '-g', 'caddy', '-m', '0750', directory], check=True)
os.sync()
""")
report.write_text(json.dumps({'version': version, 'boot': True, 'rollbackRuntimeVerified': True, 'certificateStorePreserved': True, 'acknowledgementRetry': True, 'interruptionRecovery': True}, indent=2))
print(report.read_text())
