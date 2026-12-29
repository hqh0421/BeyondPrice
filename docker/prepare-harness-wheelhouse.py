"""Prepare/verify a pinned Qianzhi Harness SDK wheelhouse. Host network is optional; Docker build is offline."""
import argparse
import base64
import csv
from email import policy
from email.parser import BytesParser
import io
import os
import stat
import venv
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

SDK_SHA = "0e4b1d6805383b02e5c3888ecb03ac196834c1ec"
SDK_WHEEL = "qianzhi_harness-0.4.0.dev2-py3-none-any.whl"
SDK_BUILD_LOCK = "setuptools==84.2.1 --hash=sha256:ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2\n"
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
    ap.add_argument("--platform", choices=("manylinux2014_x86_64", "musllinux_1_1_x86_64"), default="manylinux2014_x86_64")
    a=ap.parse_args(); repo=a.sdk_repo.resolve(); out=a.output.resolve();out.mkdir(parents=True,exist_ok=True)
    lock = LOCK if a.platform == "manylinux2014_x86_64" else LOCK.with_name("harness-requirements-alpine.lock")
    if git(repo,"rev-parse",SDK_SHA).decode().strip()!=SDK_SHA:
        raise RuntimeError("SDK source commit mismatch")
    if a.download:
        subprocess.run([sys.executable,"-m","pip","download","--disable-pip-version-check","--no-input","--require-hashes","--no-deps","--only-binary=:all:","--platform",a.platform,"--implementation","cp","--python-version","312","--abi","cp312","--index-url","https://pypi.org/simple","-r",str(lock),"-d",str(out)],check=True)
        with tempfile.TemporaryDirectory(prefix="bp-sdk-source-") as temp:
            z=Path(temp)/"sdk.zip"; src=Path(temp)/"sdk"
            subprocess.run(["git","-C",str(repo),"archive","--format=zip","-o",str(z),SDK_SHA],check=True)
            with zipfile.ZipFile(z) as archive: archive.extractall(src)  # trusted own Git tree, fixed commit
            # Resolve only the pinned, hash-verified build backend.  The SDK build
            # runs with no package index and no automatic build isolation downloads.
            tooling=Path(temp)/"tooling"; tooling.mkdir()
            build_lock=tooling/"build.lock";build_lock.write_text(SDK_BUILD_LOCK,encoding="ascii")
            subprocess.run([sys.executable,"-m","pip","download","--disable-pip-version-check","--no-input","--require-hashes","--no-deps","--only-binary=:all:","--index-url","https://pypi.org/simple","-r",str(build_lock),"-d",str(tooling)],check=True)
            build_venv=Path(temp)/"build-env";venv.EnvBuilder(with_pip=True).create(build_venv)
            build_python=build_venv/("Scripts/python.exe" if os.name=="nt" else "bin/python")
            subprocess.run([str(build_python),"-m","pip","install","--disable-pip-version-check","--no-input","--no-index","--no-deps","--require-hashes","--find-links",str(tooling),"-r",str(build_lock)],check=True)
            subprocess.run([str(build_python),"-m","pip","wheel","--disable-pip-version-check","--no-input","--no-build-isolation","--no-deps","--no-index","--wheel-dir",str(out),str(src)],check=True)
    expected={line.split("--hash=sha256:")[1].strip() for line in lock.read_text().splitlines() if line and not line.startswith("#")}
    wheels=[p for p in out.glob("*.whl") if p.name!=SDK_WHEEL]
    if len(wheels)!=len(expected) or {digest(p) for p in wheels}!=expected:
        raise RuntimeError("Locked dependency wheel hashes or count mismatch")
    sdk=out/SDK_WHEEL
    source_paths=[x for x in git(repo,"ls-tree","-r","--name-only",SDK_SHA,"src/qianzhi_harness").decode().splitlines() if x.endswith(".py")]
    with zipfile.ZipFile(sdk) as z:
        dist="qianzhi_harness-0.4.0.dev2.dist-info/"
        package_paths={x.removeprefix("src/") for x in source_paths}
        metadata_paths={dist+x for x in ("licenses/LICENSE", "METADATA", "WHEEL", "top_level.txt", "RECORD")}
        names=z.namelist();expected_paths=package_paths|metadata_paths
        if len(names)!=len(expected_paths) or set(names)!=expected_paths:
            raise RuntimeError("SDK wheel manifest mismatch (unexpected files or duplicate names)")
        if any(stat.S_ISLNK(info.external_attr >> 16) for info in z.infolist()):
            raise RuntimeError("SDK wheel symlink is forbidden")
        metadata=BytesParser(policy=policy.default).parsebytes(z.read(dist+"METADATA"))
        expected_requires={
            'pydantic>=2.9',
            'httpx>=0.27',
            'aiosqlite>=0.20',
            'typing-extensions>=4.12.2; python_version < "3.12"',
            'mcp<2,>=1.30; extra == "mcp"',
            'jsonschema<5,>=4.25; extra == "mcp"',
            'a2a-sdk[http-server]==1.4.1; extra == "a2a"',
            'uvicorn==0.58.0; extra == "a2a"',
            'psycopg[binary]<4,>=3.3; extra == "postgres"',
            'mcp<2,>=1.30; extra == "all"',
            'jsonschema<5,>=4.25; extra == "all"',
            'a2a-sdk[http-server]==1.4.1; extra == "all"',
            'uvicorn==0.58.0; extra == "all"',
            'psycopg[binary]<4,>=3.3; extra == "all"',
            'pytest>=8.3; extra == "dev"',
            'pytest-asyncio>=0.24; extra == "dev"',
            'ruff>=0.7; extra == "dev"',
        }
        wheel_meta=BytesParser(policy=policy.default).parsebytes(z.read(dist+"WHEEL"))
        if (metadata["Name"]!="qianzhi-harness" or metadata["Version"]!="0.4.0.dev2" or metadata["Requires-Python"]!=">=3.11"
                or set(metadata.get_all("Requires-Dist", []))!=expected_requires
                or wheel_meta["Root-Is-Purelib"]!="true" or wheel_meta.get_all("Tag",[])!=["py3-none-any"]
                or z.read(dist+"top_level.txt")!=b"qianzhi_harness\n"):
            raise RuntimeError("SDK wheel metadata mismatch")
        rows=list(csv.reader(io.StringIO(z.read(dist+"RECORD").decode("utf-8"))))
        if any(len(row)!=3 for row in rows) or len(rows)!=len(expected_paths) or {row[0] for row in rows}!=expected_paths:
            raise RuntimeError("SDK wheel RECORD manifest mismatch")
        for name, check, size in rows:
            if name==dist+"RECORD":
                if check or size: raise RuntimeError("SDK RECORD self-entry mismatch")
                continue
            data=z.read(name);digest64=base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
            if check!="sha256="+digest64 or size!=str(len(data)):
                raise RuntimeError("SDK wheel RECORD hash mismatch: "+name)
        for name in source_paths:
            if normalized(z.read(name.removeprefix("src/")))!=normalized(git(repo,"show",SDK_SHA+":"+name)): raise RuntimeError("SDK wheel source bytes mismatch: "+name)
        licenses=[x for x in z.namelist() if x.endswith("/LICENSE")]
        if len(licenses)!=1 or normalized(z.read(licenses[0]))!=normalized(git(repo,"show",SDK_SHA+":LICENSE")):raise RuntimeError("SDK LICENSE mismatch")
    shutil.copyfile(lock,out/LOCK.name)
    files=sorted([*wheels,sdk,out/LOCK.name]);(out/"SHA256SUMS").write_text("".join(f"{digest(p)}  {p.name}\n" for p in files),encoding="ascii",newline="\n")
    print(f"Verified {len(wheels)} dependency wheels and {len(source_paths)} SDK source files at {SDK_SHA}; SDK SHA256 {digest(sdk)}")

if __name__=="__main__": main()
