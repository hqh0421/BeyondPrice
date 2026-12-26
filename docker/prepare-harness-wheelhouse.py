"""Prepare/verify a pinned Qianzhi Harness SDK wheelhouse. Host network is optional; Docker build is offline."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

SDK_SHA = "fe691932a986284aa8fa29de6163517f5011ef26"
SDK_WHEEL = "qianzhi_harness-0.2.0-py3-none-any.whl"
LOCK = Path(__file__).with_name("harness-requirements.lock")

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def normalized(data):
    # Git on Windows may export CRLF; no other byte difference is permitted.
    return data.replace(b"\r\n", b"\n")

def git(repo,*args):
    return subprocess.check_output(["git","-C",str(repo),*args])

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sdk-repo",required=True,type=Path)
    ap.add_argument("--output",required=True,type=Path)
    ap.add_argument("--download",action="store_true",help="Explicitly download locked wheel dependencies and build source wheel")
    a=ap.parse_args(); repo=a.sdk_repo.resolve(); out=a.output.resolve();out.mkdir(parents=True,exist_ok=True)
    assert git(repo,"rev-parse",SDK_SHA).decode().strip()==SDK_SHA
    if a.download:
        subprocess.run([sys.executable,"-m","pip","download","--disable-pip-version-check","--no-input","--require-hashes","--no-deps","--only-binary=:all:","--platform","manylinux2014_x86_64","--implementation","cp","--python-version","312","--abi","cp312","--index-url","https://pypi.org/simple","-r",str(LOCK),"-d",str(out)],check=True)
        with tempfile.TemporaryDirectory(prefix="bp-sdk-source-") as temp:
            z=Path(temp)/"sdk.zip"; src=Path(temp)/"sdk"
            subprocess.run(["git","-C",str(repo),"archive","--format=zip","-o",str(z),SDK_SHA],check=True)
            with zipfile.ZipFile(z) as archive: archive.extractall(src)  # trusted own Git tree, fixed commit
            subprocess.run([sys.executable,"-m","pip","wheel","--disable-pip-version-check","--no-input","--no-deps","--index-url","https://pypi.org/simple","--wheel-dir",str(out),str(src)],check=True)
    expected={line.split("--hash=sha256:")[1].strip() for line in LOCK.read_text().splitlines() if line and not line.startswith("#")}
    wheels=[p for p in out.glob("*.whl") if p.name!=SDK_WHEEL]
    if len(wheels)!=len(expected) or {digest(p) for p in wheels}!=expected:
        raise RuntimeError("Locked dependency wheel hashes or count mismatch")
    sdk=out/SDK_WHEEL
    source_paths=[x for x in git(repo,"ls-tree","-r","--name-only",SDK_SHA,"src/qianzhi_harness").decode().splitlines() if x.endswith(".py")]
    with zipfile.ZipFile(sdk) as z:
        actual={x for x in z.namelist() if x.startswith("qianzhi_harness/") and not x.endswith("/")}
        if actual!={x.removeprefix("src/") for x in source_paths}: raise RuntimeError("SDK wheel source manifest mismatch")
        for name in source_paths:
            if normalized(z.read(name.removeprefix("src/")))!=normalized(git(repo,"show",SDK_SHA+":"+name)): raise RuntimeError("SDK wheel source bytes mismatch: "+name)
        licenses=[x for x in z.namelist() if x.endswith("/LICENSE")]
        if len(licenses)!=1 or normalized(z.read(licenses[0]))!=normalized(git(repo,"show",SDK_SHA+":LICENSE")):raise RuntimeError("SDK LICENSE mismatch")
    shutil.copyfile(LOCK,out/LOCK.name)
    files=sorted([*wheels,sdk,out/LOCK.name]);(out/"SHA256SUMS").write_text("".join(f"{digest(p)}  {p.name}\n" for p in files),encoding="ascii",newline="\n")
    print(f"Verified {len(wheels)} dependency wheels and {len(source_paths)} SDK source files at {SDK_SHA}; SDK SHA256 {digest(sdk)}")

if __name__=="__main__": main()
