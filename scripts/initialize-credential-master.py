"""Create or verify the dedicated Docker credential master without printing it."""
import argparse
import re
import subprocess

_INITIALIZE = """
import os
import stat
path = '/keys/master.key'
try:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
except FileExistsError:
    fd = None
if fd is not None:
    with os.fdopen(fd, 'wb') as f:
        f.write(os.urandom(32))
        f.flush()
        os.fsync(f.fileno())
        os.fchown(f.fileno(), 10001, 10001)
        os.fchmod(f.fileno(), 0o400)
        os.fsync(f.fileno())
    directory = os.open('/keys', os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
s = os.lstat(path)
if not stat.S_ISREG(s.st_mode) or stat.S_IMODE(s.st_mode) != 0o400 or s.st_size != 32 or s.st_uid != 10001:
    raise SystemExit('Master exists but is invalid. Restore the original securely; it was not replaced.')
print('Credential-master volume ready. No secret displayed.')
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--volume', default='beyondprice_credential_master')
    parser.add_argument('--image', default='beyondprice-workspace:latest', help='Existing trusted, locally built workspace image')
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{1,100}", args.volume):
        parser.error("invalid volume name")
    if not args.image or args.image.startswith("-"):
        parser.error("invalid image")
    if subprocess.run(['docker','image','inspect',args.image], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        parser.error("local trusted workspace image is required; nothing was downloaded")
    subprocess.run(['docker','volume','create',args.volume], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(['docker','run','--pull','never','--rm','--network','none','--read-only',
                    '--cap-drop','ALL','--cap-add','CHOWN','--cap-add','FOWNER','--security-opt','no-new-privileges',
                    '--user','0:0','--mount',f'type=volume,source={args.volume},target=/keys',
                    '--entrypoint','python',args.image,'-c',_INITIALIZE], check=True)


if __name__ == '__main__':
    main()
