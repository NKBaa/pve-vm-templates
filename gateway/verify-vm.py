import base64
import hashlib
import json
import pathlib
import socket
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

source = pathlib.Path('gateway/upgrade.py').read_text()
binary = pathlib.Path('idc-gateway').read_bytes()
spec = {'jobId': 'release-failure', 'version': '0.3.2', 'supportedVersions': ['0.1.0', '0.1.1', '0.2.0', '0.3.0', '0.3.1', '0.3.2'],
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


assert upgrade()['version'] == '0.3.2'
assert upgrade()['replayed'] is True
execute("import pathlib,json;p=pathlib.Path('/usr/local/bin/.idc-gateway-upgrade.json');s=json.loads(p.read_text());s['phase']='installing';p.write_text(json.dumps(s))")
spec['jobId'] = 'release-interrupted'
assert upgrade()['version'] == '0.3.2'
assert execute("import pathlib;print(pathlib.Path('/var/lib/caddy/.local/share/caddy/idc-upgrade-proof').read_text())").strip() == 'certificate-store-preserved'
pathlib.Path('verification.json').write_text(json.dumps({'version': '0.3.2', 'boot': True, 'rollbackRuntimeVerified': True, 'certificateStorePreserved': True, 'acknowledgementRetry': True, 'interruptionRecovery': True}, indent=2))
print(pathlib.Path('verification.json').read_text())
